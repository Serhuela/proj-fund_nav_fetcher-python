"""Verifica code/services/nav_collector.py con proveedores y datos simulados.

Cubre selección por fecha y prioridad, fallos parciales, identidad del fondo,
renovación del catálogo y parada entre consultas. No prueba HTTP, SQL ni espera.
"""

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from http.client import IncompleteRead
from threading import Event
from unittest.mock import Mock, call

import pytest

from models.collection_target import CollectionSource, CollectionTarget
from models.data_source import DataSource
from models.fund import Fund
from models.fund_source import FundSource
from models.nav_quote import NavQuote
from nav_crawlers.nav_crawler import NavCrawler
from services.data_service import DataService
from services.nav_collector import NavCollector


FUND = Fund(1, "ES0152769032", "Fondo de prueba", "EUR")
FIRST = CollectionSource(
    FundSource(10, FUND.id, 20, priority=1),
    DataSource(20, "first", "Principal", "https://example.org"),
)
SECOND = CollectionSource(
    FundSource(11, FUND.id, 21, priority=2),
    DataSource(21, "second", "Alternativo", "https://example.org"),
)
QUOTE = NavQuote(
    FUND.isin, Decimal("44.934900"), date(2026, 10, 16), "EUR",
    datetime(2026, 10, 20, tzinfo=timezone.utc),
)


@pytest.fixture
def scenario():
    """Prepara un fondo con dos proveedores ordenados y ningún NAV guardado.

    Returns:
        Servicio simulado, dos crawlers simulados y recolector listo para una ronda.
    """
    data = Mock(spec=DataService)
    data.get_collection_targets.return_value = (CollectionTarget(FUND, (FIRST, SECOND), None),)
    first = Mock(spec=NavCrawler)
    second = Mock(spec=NavCrawler)
    first.get_latest_nav.return_value = QUOTE
    second.get_latest_nav.return_value = QUOTE
    collector = NavCollector(data, {"first": first, "second": second})
    return data, first, second, collector


def test_elige_la_fecha_mas_reciente_aunque_el_proveedor_tenga_menos_prioridad(scenario):
    """Consulta ambos proveedores y guarda el dato más reciente con su origen.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
    """
    data, first, second, collector = scenario
    first.get_latest_nav.return_value = replace(QUOTE, nav_date=date(2026, 10, 15))

    collector.collect_once()

    data.save_nav.assert_called_once_with(FUND, SECOND.association, QUOTE)


def test_en_empate_de_fecha_conserva_el_proveedor_prioritario(scenario):
    """La prioridad resuelve fechas iguales aunque los valores sean distintos.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
    """
    data, first, second, collector = scenario
    second.get_latest_nav.return_value = replace(QUOTE, nav_value=Decimal("50"))

    collector.collect_once()

    data.save_nav.assert_called_once_with(FUND, FIRST.association, QUOTE)


@pytest.mark.parametrize("error", [TimeoutError(), ValueError("Sin valoraciones")])
def test_un_proveedor_fallido_no_impide_guardar_el_dato_del_otro(scenario, error):
    """Un fallo de red o datos permite continuar con la fuente alternativa.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
        error: Fallo de la fuente principal.
    """
    data, first, second, collector = scenario
    first.get_latest_nav.side_effect = error

    collector.collect_once()

    data.save_nav.assert_called_once_with(FUND, SECOND.association, QUOTE)


@pytest.mark.parametrize("changes", [{"isin": "ES0123456789"}, {"currency": "USD"}])
def test_descarta_datos_de_otro_fondo_o_divisa_antes_de_elegir(scenario, changes):
    """Una fecha más reciente no convierte en válido un dato ajeno al fondo.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
        changes: Identidad incorrecta publicada por el primer proveedor.
    """
    data, first, second, collector = scenario
    first.get_latest_nav.return_value = replace(QUOTE, nav_date=date(2026, 10, 19), **changes)

    collector.collect_once()

    data.save_nav.assert_called_once_with(FUND, SECOND.association, QUOTE)


def test_un_proveedor_sin_crawler_no_bloquea_las_otras_fuentes(scenario):
    """Una asociación de catálogo sin implementación permite usar la alternativa.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
    """
    data, first, second, _ = scenario
    collector = NavCollector(data, {"second": second})

    collector.collect_once()

    data.save_nav.assert_called_once_with(FUND, SECOND.association, QUOTE)


def test_si_un_fondo_no_tiene_datos_continua_con_el_siguiente(scenario):
    """El fallo de todas las fuentes de un fondo no impide recoger otro.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
    """
    data, first, second, collector = scenario
    other = replace(FUND, id=2, isin="ES0123456789")
    other_source = replace(FIRST, association=replace(FIRST.association, id=12, fund_id=2))
    data.get_collection_targets.return_value = (
        CollectionTarget(FUND, (FIRST, SECOND), None),
        CollectionTarget(other, (other_source,), None),
    )
    other_quote = replace(QUOTE, isin=other.isin)
    first.get_latest_nav.side_effect = [TimeoutError(), other_quote]
    second.get_latest_nav.side_effect = ValueError("Sin datos")

    collector.collect_once()

    data.save_nav.assert_called_once_with(other, other_source.association, other_quote)


def test_una_respuesta_http_incompleta_no_interrumpe_la_ronda(scenario, caplog):
    """Registra el fallo, guarda otro fondo y vuelve a consultar el primero.

    Args:
        scenario: Recolector con proveedores y persistencia simulados.
        caplog: Captura de los avisos emitidos durante la recogida.
    """
    data, first, _, collector = scenario
    other = replace(FUND, id=2, isin="ES0123456789")
    other_source = replace(FIRST, association=replace(FIRST.association, id=12, fund_id=2))
    other_quote = replace(QUOTE, isin=other.isin)
    data.get_collection_targets.return_value = (
        CollectionTarget(FUND, (FIRST,), None),
        CollectionTarget(other, (other_source,), None),
    )
    first.get_latest_nav.side_effect = [
        IncompleteRead(b"partial", 1), other_quote, QUOTE, other_quote,
    ]

    collector.collect_once()

    data.save_nav.assert_called_once_with(other, other_source.association, other_quote)
    assert f"No se pudo consultar {FUND.isin} en first (IncompleteRead)." in caplog.messages

    collector.collect_once()

    assert data.save_nav.call_args_list == [
        call(other, other_source.association, other_quote),
        call(FUND, FIRST.association, QUOTE),
        call(other, other_source.association, other_quote),
    ]


def test_no_guarda_una_fecha_anterior_a_la_ultima_almacenada(scenario):
    """La recogida de la última valoración no rellena huecos históricos.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
    """
    data, first, second, collector = scenario
    data.get_collection_targets.return_value = (
        CollectionTarget(FUND, (FIRST, SECOND), date(2026, 10, 19)),
    )

    collector.collect_once()

    data.save_nav.assert_not_called()


def test_contrasta_tambien_una_fecha_ya_guardada(scenario):
    """Una fecha igual pasa al servicio para detectar cambios sin sobrescribir.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
    """
    data, first, second, collector = scenario
    data.get_collection_targets.return_value = (
        CollectionTarget(FUND, (FIRST, SECOND), QUOTE.nav_date),
    )

    collector.collect_once()

    data.save_nav.assert_called_once_with(FUND, FIRST.association, QUOTE)


def test_cada_ronda_lee_los_fondos_activos_del_catalogo(scenario):
    """Desactivar los fondos entre rondas impide nuevas escrituras.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
    """
    data, first, second, collector = scenario
    data.get_collection_targets.side_effect = [
        (CollectionTarget(FUND, (FIRST,), None),), (),
    ]

    collector.collect_once()
    collector.collect_once()

    data.save_nav.assert_called_once_with(FUND, FIRST.association, QUOTE)


def test_la_parada_evita_nuevas_consultas_y_escrituras(scenario):
    """Una señal durante una consulta evita iniciar la siguiente o guardar.

    Args:
        scenario: Fondo con dos proveedores y dependencias simuladas.
    """
    data, first, second, _ = scenario
    stop = Event()

    def receive_and_stop(isin):
        """Termina la consulta simulada después de señalar la parada.

        Args:
            isin: Identificador solicitado al proveedor.

        Returns:
            Valoración recibida en la consulta que estaba en curso.
        """
        stop.set()
        return QUOTE

    first.get_latest_nav.side_effect = receive_and_stop
    collector = NavCollector(data, {"first": first, "second": second}, stop_event=stop)

    collector.collect_once()

    second.get_latest_nav.assert_not_called()
    data.save_nav.assert_not_called()
