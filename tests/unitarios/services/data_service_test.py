"""Verifica code/services/data_service.py con PostgreSQL simulado.

Resolver asociaciones: traducción en bloque y rechazo de referencias ausentes.
Importar ficheros: rechazo de estructuras inválidas antes de acceder a datos.
También comprueba la correspondencia del fondo y divisa y el resultado del
guardado de valoraciones nuevas o existentes.
La carga válida y su reversión se verifican en integración. Quedan fuera la
lectura de ficheros, el SQL real, las reglas de los repositorios y los logs.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import Mock

import pytest

from database.postgres import Postgres
from models.fund import Fund
from models.fund_source import FundSource
from models.nav_quote import NavQuote
from services.data_service import DataService


@pytest.fixture
def service():
    """Construye el servicio con una conexión simulada.

    Returns:
        Servicio y conexión simulada, sin resultados de consultas preparados.
    """
    postgres = Mock(spec=Postgres)
    return DataService(postgres, schema="test_schema"), postgres


# --- Resolver asociaciones. ---


def test_associations_use_two_bulk_lookups_and_preserve_row_order(service):
    """Resuelve referencias repetidas con dos consultas y conserva las filas.

    Args:
        service: Servicio y conexión simulada.
    """
    data, postgres = service
    postgres.fetch_all.side_effect = [
        [{"isin": "ES0123456789", "id": 18}, {"isin": "ES0152769032", "id": 17}],
        [{"code": "other", "id": 24}, {"code": "quefondos", "id": 23}],
    ]
    records = [
        {"fund_isin": "ES0152769032", "source_code": "quefondos", "priority": 1},
        {"fund_isin": "ES0123456789", "source_code": "quefondos", "priority": 2},
        {"fund_isin": "ES0152769032", "source_code": "other", "priority": 3},
        {"fund_isin": "ES0152769032", "source_code": "quefondos", "priority": 1},
    ]
    original_records = [dict(record) for record in records]

    resolved = data._resolve_fund_sources(records)

    assert resolved == [
        {"fund_id": 17, "source_id": 23, "priority": 1},
        {"fund_id": 18, "source_id": 23, "priority": 2},
        {"fund_id": 17, "source_id": 24, "priority": 3},
        {"fund_id": 17, "source_id": 23, "priority": 1},
    ]
    assert records == original_records
    assert postgres.fetch_all.call_count == 2
    fund_lookup, source_lookup = postgres.fetch_all.call_args_list
    fund_references = fund_lookup.args[1][0]
    source_references = source_lookup.args[1][0]
    assert len(fund_references) == 2
    assert set(fund_references) == {"ES0152769032", "ES0123456789"}
    assert len(source_references) == 2
    assert set(source_references) == {"quefondos", "other"}
    postgres.execute.assert_not_called()
    postgres.commit.assert_not_called()
    postgres.rollback.assert_not_called()


@pytest.mark.parametrize("missing_reference", ["fund", "source"])
def test_resolution_rejects_missing_reference(service, missing_reference):
    """Rechaza las asociaciones si falta el fondo o proveedor de una fila.

    Args:
        service: Servicio y conexión simulada.
        missing_reference: Catálogo que omite la referencia de la segunda fila.
    """
    data, postgres = service
    funds = [{"isin": "ES0152769032", "id": 17}]
    sources = [{"code": "quefondos", "id": 23}]
    if missing_reference != "fund":
        funds.append({"isin": "ES0123456789", "id": 18})
    if missing_reference != "source":
        sources.append({"code": "other", "id": 24})
    postgres.fetch_all.side_effect = [funds, sources]

    with pytest.raises(ValueError):
        data._resolve_fund_sources([
            {"fund_isin": "ES0152769032", "source_code": "quefondos"},
            {"fund_isin": "ES0123456789", "source_code": "other"},
        ])

    assert postgres.fetch_all.call_count == 2
    postgres.rollback.assert_not_called()
    postgres.commit.assert_not_called()


# --- Importar ficheros: 1. Rechazar una carga con estructura inválida. ---


@pytest.mark.parametrize(("table", "columns", "rows"), [
    # La tabla no está entre los destinos admitidos por el servicio.
    ("unknown", ["isin"], [("ES0152769032",)]),
    # La cabecera declara dos columnas, pero la fila solo contiene un valor.
    ("funds", ["isin", "name"], [("ES0152769032",)]),
    # Mezcla ISIN e ID de proveedor; debe usar ambas referencias externas o ambos IDs.
    ("fund_sources", ["fund_isin", "source_id"], [("ES0152769032", 23)]),
])
def test_rejects_invalid_import_before_accessing_data(service, table, columns, rows):
    """Rechaza una carga inválida antes de consultar o escribir.

    Args:
        service: Servicio y conexión simulada.
        table: Destino solicitado.
        columns: Cabecera de la carga.
        rows: Valores de la carga.
    """
    data, postgres = service
    with pytest.raises(ValueError):
        data.import_catalog(table, columns, rows)
    assert postgres.mock_calls == []


@pytest.mark.parametrize("invalid_field", ["isin", "currency", "association"])
def test_no_guarda_una_valoracion_que_no_corresponde_al_fondo(service, invalid_field):
    """Evita atribuir un dato a otro fondo, divisa o ruta antes de escribir.

    Args:
        service: Servicio y conexión simulada.
        invalid_field: Correspondencia que no cumple la valoración recibida.
    """


    data, postgres = service
    fund = Fund(1, "ES0152769032", "Prueba", "EUR")
    association = FundSource(10, 2 if invalid_field == "association" else 1, 20)
    quote = NavQuote(
        "ES0123456789" if invalid_field == "isin" else fund.isin,
        Decimal("44.934900"), date(2026, 10, 16),
        "USD" if invalid_field == "currency" else "EUR",
        datetime(2026, 10, 20, tzinfo=timezone.utc),
    )

    with pytest.raises(ValueError):
        data.save_nav(fund, association, quote)

    assert postgres.mock_calls == []


@pytest.mark.parametrize("existing_value", [
    pytest.param(None, id="valoracion_nueva"),
    pytest.param(Decimal("44.934900"), id="existente_con_el_mismo_valor"),
    pytest.param(Decimal("44.934901"), id="existente_con_otro_valor"),
])
def test_guardado_informa_si_inserta_o_si_la_fecha_ya_existia(service, existing_value):
    """Informa de una inserción solo si fondo y fecha no estaban guardados.

    Una valoración existente devuelve False aunque su valor sea diferente
    del recibido. La conservación real de filas se comprueba en integración.

    Args:
        service: Servicio y conexión simulada.
        existing_value: Valor ya guardado, o None si la valoración es nueva.
    """
    data, postgres = service
    fund = Fund(1, "ES0152769032", "Prueba", "EUR")
    association = FundSource(10, 1, 20)
    nav = NavQuote(
        fund.isin,
        Decimal("44.934900"),
        date(2026, 10, 16),
        fund.currency,
        datetime(2026, 10, 20, tzinfo=timezone.utc),
    )
    if existing_value is None:
        # INSERT RETURNING devuelve una fila cuando añade la valoración.
        postgres.execute.return_value = {"fund_id": fund.id}
    else:
        # El INSERT no añade una fila y la consulta devuelve la ya existente.
        postgres.execute.side_effect = [
            None,
            {
                "fund_id": fund.id,
                "nav_date": nav.nav_date,
                "nav_value": existing_value,
                "fund_source_id": association.id,
                "fetched_at": datetime(2026, 10, 19, tzinfo=timezone.utc),
            },
        ]

    inserted = data.save_nav(fund, association, nav)

    assert inserted is (existing_value is None)
    postgres.commit.assert_called_once()
