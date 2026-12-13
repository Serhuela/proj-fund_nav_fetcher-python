"""Verifica code/services/data_service.py en PostgreSQL real.

Resolver asociaciones: IDs correctos al combinar varios fondos y proveedores.
Importar ficheros: carga confirmada de los CSV y reversión ante datos inválidos;
el rechazo de estructuras inválidas se verifica en unitarios. Usa tablas
temporales. También cubre catálogo activo, orden de rutas y persistencia de
valoraciones sin duplicados ni sobrescrituras. Quedan fuera HTTP y permisos.
"""

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from psycopg import errors, sql
from psycopg.pq import TransactionStatus

from app.catalog_csv import read_csv, read_initial_catalog
from models.nav_quote import NavQuote
from services.data_service import CatalogImportResult, DataService


pytestmark = pytest.mark.integration
MVP_DIRECTORY = Path(__file__).resolve().parents[3] / "rsc" / "first_mvp"


# --- Resolver asociaciones. ---


def test_bulk_resolution_with_multiple_funds_and_sources(postgres_with_tables_in_temporary_schema):
    """Guarda cada asociación con los IDs del fondo y proveedor correspondientes.

    Args:
        postgres_with_tables_in_temporary_schema: Conexión con las cuatro tablas temporales vacías.
    """
    service = DataService(postgres_with_tables_in_temporary_schema, schema="pg_temp")
    service.import_catalog(
        "funds", ["isin", "name", "currency"],
        [("ES0152769032", "Primero", "EUR"), ("ES0123456789", "Segundo", "EUR")],
    )
    service.import_catalog(
        "data_sources", ["code", "name", "base_url"],
        [("quefondos", "Principal", "https://example.org"),
         ("other", "Alternativo", "https://other.example.org")],
    )

    result = service.import_catalog(
        "fund_sources", ["fund_isin", "source_code", "priority"],
        [
            ("ES0152769032", "quefondos", 1),
            ("ES0123456789", "quefondos", 2),
            ("ES0152769032", "other", 3),
        ],
    )

    assert result == CatalogImportResult(inserted=3, skipped=0)
    assert postgres_with_tables_in_temporary_schema.fetch_all(
        "SELECT f.isin, ds.code, fs.priority FROM pg_temp.fund_sources AS fs "
        "JOIN pg_temp.funds AS f ON f.id = fs.fund_id "
        "JOIN pg_temp.data_sources AS ds ON ds.id = fs.source_id "
        "ORDER BY fs.priority"
    ) == [
        {"isin": "ES0152769032", "code": "quefondos", "priority": 1},
        {"isin": "ES0123456789", "code": "quefondos", "priority": 2},
        {"isin": "ES0152769032", "code": "other", "priority": 3},
    ]


# --- Importar ficheros: 2. Confirmar una carga válida y devolver sus recuentos. ---


def test_import_mvp_csv_files_and_repeat_without_changes(postgres_with_tables_in_temporary_schema):
    """Carga los CSV, confirma sus datos y comunica las inserciones y omisiones.

    Args:
        postgres_with_tables_in_temporary_schema: Conexión con las cuatro tablas temporales vacías.
    """
    service = DataService(postgres_with_tables_in_temporary_schema, schema="pg_temp")
    tables = ("funds", "data_sources", "fund_sources")
    for table in tables:
        columns, rows = read_csv(MVP_DIRECTORY / f"{table}.csv")
        result = service.import_catalog(table, columns, rows)
        assert result == CatalogImportResult(inserted=1, skipped=0)
    # El commit de la importación debe conservar los datos tras otro rollback.
    postgres_with_tables_in_temporary_schema.rollback()
    assert postgres_with_tables_in_temporary_schema.fetch_all(
        "SELECT f.isin, d.code, fs.priority, fs.active, fs.nav_url "
        "FROM pg_temp.fund_sources AS fs "
        "JOIN pg_temp.funds AS f ON f.id = fs.fund_id "
        "JOIN pg_temp.data_sources AS d ON d.id = fs.source_id"
    ) == [{
        "isin": "ES0152769032", "code": "quefondos", "priority": 1, "active": True,
        "nav_url": "https://www.quefondos.com/es/fondos/ficha/index.html?isin=ES0152769032",
    }]
    for table in tables:
        columns, rows = read_csv(MVP_DIRECTORY / f"{table}.csv")
        assert service.import_catalog(table, columns, rows) == CatalogImportResult(0, 1)


# --- Inicializar el catálogo completo desde los tres CSV del MVP. ---


def test_catalogo_inicial_crea_una_ruta_sin_valoraciones(postgres_with_tables_in_temporary_schema):
    """La primera carga registra el fondo, el proveedor y su asociación, pero ningún NAV.

    Args:
        postgres_with_tables_in_temporary_schema: Conexión con tablas temporales vacías.
    """
    postgres = postgres_with_tables_in_temporary_schema
    service = DataService(postgres, schema="pg_temp")
    catalog = read_initial_catalog(MVP_DIRECTORY)

    result = service.initialize_catalog(catalog)

    assert result["funds"] == CatalogImportResult(inserted=1, skipped=0)
    assert result["data_sources"] == CatalogImportResult(inserted=1, skipped=0)
    assert result["fund_sources"] == CatalogImportResult(inserted=1, skipped=0)
    assert postgres.fetch_all("SELECT * FROM pg_temp.fund_navs") == []


def test_catalogo_inicial_no_duplica_datos_al_repetir_la_carga(postgres_with_tables_in_temporary_schema):
    """La segunda carga omite los tres registros ya existentes.

    Args:
        postgres_with_tables_in_temporary_schema: Conexión con tablas temporales vacías.
    """
    postgres = postgres_with_tables_in_temporary_schema
    service = DataService(postgres, schema="pg_temp")
    catalog = read_initial_catalog(MVP_DIRECTORY)
    service.initialize_catalog(catalog)

    result = service.initialize_catalog(catalog)

    assert result["funds"] == CatalogImportResult(inserted=0, skipped=1)
    assert result["data_sources"] == CatalogImportResult(inserted=0, skipped=1)
    assert result["fund_sources"] == CatalogImportResult(inserted=0, skipped=1)
    assert postgres.fetch_all("SELECT isin FROM pg_temp.funds") == [{"isin": "ES0152769032"}]
    assert postgres.fetch_all("SELECT code FROM pg_temp.data_sources") == [{"code": "quefondos"}]
    assert postgres.fetch_all("SELECT priority FROM pg_temp.fund_sources") == [{"priority": 1}]


def test_catalogo_inicial_revierte_toda_la_carga_si_falla_la_asociacion(
    postgres_with_tables_in_temporary_schema,
):
    """Si falla la tercera inserción, no deben quedar ni el fondo ni el proveedor.

    Args:
        postgres_with_tables_in_temporary_schema: Conexión con tablas temporales vacías.
    """
    postgres = postgres_with_tables_in_temporary_schema
    service = DataService(postgres, schema="pg_temp")
    catalog = read_initial_catalog(MVP_DIRECTORY)

    # PostgreSQL exige prioridad positiva. Solo se altera la copia en memoria.
    catalog.routes[0]["priority"] = "0"
    with pytest.raises(errors.CheckViolation):
        service.initialize_catalog(catalog)

    assert postgres.fetch_all("SELECT * FROM pg_temp.funds") == []
    assert postgres.fetch_all("SELECT * FROM pg_temp.data_sources") == []
    assert postgres.fetch_all("SELECT * FROM pg_temp.fund_sources") == []


def test_catalogo_inicial_rechaza_un_cambio_de_divisa_sin_sobrescribir(
    postgres_with_tables_in_temporary_schema,
):
    """Una carga en USD para el mismo ISIN debe conservar la divisa original en EUR.

    Args:
        postgres_with_tables_in_temporary_schema: Conexión con tablas temporales vacías.
    """
    postgres = postgres_with_tables_in_temporary_schema
    service = DataService(postgres, schema="pg_temp")
    catalog = read_initial_catalog(MVP_DIRECTORY)
    service.initialize_catalog(catalog)

    catalog.funds[0]["currency"] = "USD"
    with pytest.raises(ValueError, match="difiere"):
        service.initialize_catalog(catalog)

    assert postgres.fetch_all("SELECT currency FROM pg_temp.funds") == [{"currency": "EUR"}]


# --- Importar ficheros: 3. Revertir una carga fallida sin dejar filas parciales. ---


def test_failed_import_leaves_no_partial_rows(postgres_with_tables_in_temporary_schema):
    """La carga falla completa si una fila incumple una restricción.

    Args:
        postgres_with_tables_in_temporary_schema: Conexión con las cuatro tablas temporales vacías.
    """
    service = DataService(postgres_with_tables_in_temporary_schema, schema="pg_temp")
    with pytest.raises(errors.CheckViolation):
        service.import_catalog(
            "funds", ["isin", "name", "currency"],
            [("ES0152769032", "Válido", "EUR"), ("ES0123456789", "Inválido", "eur")],
        )
    assert postgres_with_tables_in_temporary_schema.execute(
        "SELECT count(*) AS total FROM pg_temp.funds"
    ) == {"total": 0}


# --- Catálogo de recogida y persistencia de valoraciones. ---


@pytest.fixture
def collection_catalog(postgres_with_tables_in_temporary_schema):
    """Prepara un fondo y una ruta de recogida en las tablas temporales.

    Args:
        postgres_with_tables_in_temporary_schema: Conexión aislada con tablas vacías.

    Returns:
        Servicio real y conexión para comprobar las filas persistidas.
    """
    postgres = postgres_with_tables_in_temporary_schema
    service = DataService(postgres, schema="pg_temp")
    service.import_catalog("funds", ["isin", "name", "currency"], [
        ("ES0152769032", "Con fuente", "EUR"),
        ("ES0123456789", "Sin fuente", "EUR"),
    ])
    service.import_catalog("data_sources", ["code", "name", "base_url"], [
        ("quefondos", "Quefondos", "https://example.org"),
    ])
    service.import_catalog("fund_sources", ["fund_isin", "source_code", "external_id", "nav_url"], [
        ("ES0152769032", "quefondos", "referencia-del-proveedor", "https://example.org/nav"),
    ])
    return service, postgres


def test_catalogo_ordena_rutas_y_devuelve_la_ultima_fecha_sin_dejar_transaccion(collection_catalog):
    """Recupera objetos completos, prioridades y última fecha sin incluir fondos sin fuente.

    Args:
        collection_catalog: Servicio real y conexión con catálogo temporal.
    """
    service, postgres = collection_catalog
    target = service.get_collection_targets()[0]
    assert target.fund.isin == "ES0152769032"
    assert target.fund.name == "Con fuente"
    assert target.fund.currency == "EUR"
    assert target.sources[0].association.external_id == "referencia-del-proveedor"
    assert target.sources[0].association.nav_url == "https://example.org/nav"
    assert target.sources[0].source.name == "Quefondos"
    assert target.sources[0].source.base_url == "https://example.org"
    assert target.latest_nav_date is None
    service.save_nav(target.fund, target.sources[0].association, NavQuote(
        target.fund.isin, Decimal("44.934900"), date(2026, 10, 16), "EUR",
        datetime(2026, 10, 20, tzinfo=timezone.utc),
    ))
    service.import_catalog("data_sources", ["code", "name", "base_url"], [
        ("second", "Segundo", "https://example.org"),
        ("third", "Tercero", "https://example.org"),
    ])
    service.import_catalog("fund_sources", ["fund_isin", "source_code", "priority"], [
        (target.fund.isin, "second", 1),
        (target.fund.isin, "third", 2),
    ])
    service.import_catalog("funds", ["isin", "name", "currency"], [
        ("ES0000000001", "Otro fondo con fuente", "EUR"),
    ])
    service.import_catalog("fund_sources", ["fund_isin", "source_code"], [
        ("ES0000000001", "third"),
    ])
    targets = service.get_collection_targets()

    assert [item.fund.isin for item in targets] == ["ES0152769032", "ES0000000001"]
    assert [source.source.code for source in targets[0].sources] == ["quefondos", "second", "third"]
    assert [source.association.priority for source in targets[0].sources] == [1, 1, 2]
    assert targets[0].latest_nav_date == date(2026, 10, 16)
    assert targets[1].latest_nav_date is None
    assert [source.source.code for source in targets[1].sources] == ["third"]
    assert targets[1].sources[0].association.fund_id == targets[1].fund.id
    # La siguiente consulta HTTP no debe mantener una transacción de lectura abierta.
    assert postgres._connection.info.transaction_status == TransactionStatus.IDLE


@pytest.mark.parametrize("table", ["funds", "data_sources", "fund_sources"])
def test_catalogo_excluye_fondos_proveedores_y_asociaciones_inactivos(collection_catalog, table):
    """Cualquiera de los tres interruptores de actividad impide consultar la ruta.

    Args:
        collection_catalog: Servicio real y conexión con catálogo temporal.
        table: Elemento del catálogo que se desactiva.
    """
    service, postgres = collection_catalog
    postgres.execute(sql.SQL("UPDATE {} SET active = false").format(sql.Identifier("pg_temp", table)))
    postgres.commit()

    assert service.get_collection_targets() == ()


def test_guardar_repetir_y_recibir_una_discrepancia_conserva_la_fila_original(collection_catalog, caplog):
    """Mantiene precisión, procedencia y recogida al repetir o cambiar un valor del mismo día.

    Args:
        collection_catalog: Servicio real y conexión con catálogo temporal.
        caplog: Captura de la discrepancia registrada sin sobrescribir el dato.
    """
    service, postgres = collection_catalog
    target = service.get_collection_targets()[0]
    quote = NavQuote(
        target.fund.isin, Decimal("44.9349001234567890123456789"), date(2026, 10, 16),
        "EUR", datetime(2026, 10, 20, tzinfo=timezone.utc),
    )
    association = target.sources[0].association
    assert service.save_nav(target.fund, association, quote) is True
    assert service.save_nav(target.fund, association, quote) is False
    changed = replace(quote, nav_value=Decimal("50"), fetched_at=quote.fetched_at.replace(hour=6))
    assert service.save_nav(target.fund, association, changed) is False
    # La confirmación debe sobrevivir a otra reversión, sin filas duplicadas.
    postgres.rollback()

    assert postgres.fetch_all("SELECT * FROM pg_temp.fund_navs") == [{
        "fund_id": target.fund.id,
        "nav_date": quote.nav_date,
        "nav_value": quote.nav_value,
        "fund_source_id": association.id,
        "fetched_at": quote.fetched_at,
    }]
    assert "Discrepancia" in caplog.text


def test_guarda_otra_fecha_y_actualiza_la_ultima_del_catalogo(collection_catalog):
    """Cada día nuevo añade una fila sin alterar las valoraciones previas.

    Args:
        collection_catalog: Servicio real y conexión con catálogo temporal.
    """
    service, postgres = collection_catalog
    target = service.get_collection_targets()[0]
    for nav_date in (date(2026, 10, 15), date(2026, 10, 16)):
        assert service.save_nav(target.fund, target.sources[0].association, NavQuote(
            target.fund.isin, Decimal("44.934900"), nav_date, "EUR",
            datetime(2026, 10, 20, tzinfo=timezone.utc),
        )) is True

    assert service.get_collection_targets()[0].latest_nav_date == date(2026, 10, 16)
    assert postgres.execute("SELECT count(*) AS total FROM pg_temp.fund_navs") == {"total": 2}


def test_un_guardado_fallido_revierte_y_permite_otro_valido(collection_catalog):
    """Una restricción SQL fallida no deja la conexión inutilizable para el siguiente dato.

    Args:
        collection_catalog: Servicio real y conexión con catálogo temporal.
    """
    service, postgres = collection_catalog
    target = service.get_collection_targets()[0]
    quote = NavQuote(
        target.fund.isin, Decimal("-1"), date(2026, 10, 16), "EUR",
        datetime(2026, 10, 20, tzinfo=timezone.utc),
    )
    with pytest.raises(errors.CheckViolation):
        service.save_nav(target.fund, target.sources[0].association, quote)

    assert service.save_nav(target.fund, target.sources[0].association, replace(
        quote, nav_value=Decimal("44.934900"),
    )) is True
    assert postgres.execute("SELECT count(*) AS total FROM pg_temp.fund_navs") == {"total": 1}
    assert postgres.fetch_all("SELECT nav_value FROM pg_temp.fund_navs") == [{"nav_value": Decimal("44.934900")}]
