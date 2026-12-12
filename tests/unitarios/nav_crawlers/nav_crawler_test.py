"""Pruebas unitarias de code/nav_crawlers/nav_crawler.py.

Exige excluir fechas futuras, incluir el límite solicitado y conservar el dato
obtenido. Distingue una búsqueda sin resultados de una obtención fallida.
Usa un proveedor simulado; no cubre HTTP, parseo HTML ni persistencia.
"""

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from models.nav_quote import NavQuote
from nav_crawlers.nav_crawler import NavCrawler


ISIN = "ES0152769032"
FETCHED_AT = datetime(2026, 10, 18, 12, 30, tzinfo=timezone.utc)
QUOTES = (
    NavQuote(ISIN, Decimal("45.507708"), date(2026, 10, 15), "EUR", FETCHED_AT),
    NavQuote(ISIN, Decimal("143.123456789123456789"), date(2026, 8, 31), "EUR", FETCHED_AT),
    NavQuote(ISIN, Decimal("44.500000"), date(2026, 9, 30), "EUR", FETCHED_AT),
)


class _StubCrawler(NavCrawler):
    """Ofrece resultados conocidos o un fallo sin acceder a un proveedor real."""

    def __init__(
        self, quotes: tuple[NavQuote, ...] = QUOTES, *, error: OSError | None = None
    ) -> None:
        """Recibe el escenario que se exige interpretar a las consultas.

        Args:
            quotes: Valoraciones disponibles, sin orden cronológico.
            error: Fallo de obtención que se debe comunicar al llamador.
        """
        self._quotes = quotes
        self._error = error

    def _fetch_data(self, isin: str, *, timeout: float = 30.0) -> tuple[NavQuote, ...]:
        """Entrega el resultado del escenario sin consultar una web.

        Args:
            isin: Identificador recibido; el escenario ya contiene su fondo.
            timeout: Espera recibida; este doble no realiza operaciones de red.

        Returns:
            Valoraciones disponibles en el escenario.

        Raises:
            OSError: Si el escenario representa un fallo de obtención.
        """
        if self._error is not None:
            raise self._error
        return self._quotes


def test_latest_selecciona_por_fecha_y_conserva_la_valoracion_completa() -> None:
    """Un precio antiguo mayor no cambia cuál es la valoración más reciente."""
    quote = _StubCrawler().get_latest_nav(ISIN)

    assert quote == NavQuote(
        isin=ISIN,
        nav_value=Decimal("45.507708"),
        nav_date=date(2026, 10, 15),
        currency="EUR",
        fetched_at=FETCHED_AT,
    )


@pytest.mark.parametrize(
    ("target_date", "expected_date", "expected_value"),
    [
        (date(2026, 10, 18), date(2026, 10, 15), "45.507708"),
        (date(2026, 10, 15), date(2026, 10, 15), "45.507708"),
        (date(2026, 10, 14), date(2026, 9, 30), "44.500000"),
        (date(2026, 9, 30), date(2026, 9, 30), "44.500000"),
        (date(2026, 9, 1), date(2026, 8, 31), "143.123456789123456789"),
        (date(2026, 8, 31), date(2026, 8, 31), "143.123456789123456789"),
        (date(2026, 8, 30), None, None),
    ],
)
def test_consulta_historica_selecciona_la_fecha_mas_reciente_hasta_el_limite(
    target_date: date, expected_date: date | None, expected_value: str | None
) -> None:
    """Exige igualdad inclusiva, selección entre fechas y ausencia de resultados.

    Args:
        target_date: Fecha máxima admitida por la consulta.
        expected_date: Fecha esperada, o None si no hay una valoración admisible.
        expected_value: Valor decimal esperado, incluidos los ceros publicados.
    """
    quote = _StubCrawler().get_nav_on_or_before(ISIN, target_date)

    if expected_date is None:
        assert quote is None
    else:
        assert quote is not None
        assert quote.nav_date == expected_date
        assert str(quote.nav_value) == expected_value
        assert quote.isin == ISIN
        assert quote.currency == "EUR"
        assert quote.fetched_at == FETCHED_AT


def test_descarta_fechas_posteriores_al_dia_de_recogida_utc() -> None:
    """Ambas consultas admiten el día de recogida aunque exista un punto posterior."""
    valid = NavQuote(ISIN, Decimal("45"), date(2026, 10, 18), "EUR", FETCHED_AT)
    future = NavQuote(ISIN, Decimal("46"), date(2026, 10, 19), "EUR", FETCHED_AT)
    crawler = _StubCrawler((future, valid))

    assert crawler.get_latest_nav(ISIN) == valid
    assert crawler.get_nav_on_or_before(ISIN, future.nav_date) == valid


def test_serie_solo_con_fechas_futuras_no_ofrece_valoraciones() -> None:
    """Una fecha futura no se devuelve aunque coincida con el límite solicitado."""
    future = NavQuote(ISIN, Decimal("46"), date(2026, 10, 19), "EUR", FETCHED_AT)
    crawler = _StubCrawler((future,))

    with pytest.raises(ValueError):
        crawler.get_latest_nav(ISIN)
    assert crawler.get_nav_on_or_before(ISIN, future.nav_date) is None


def test_serie_vacia_falla_para_latest_y_no_tiene_resultado_historico() -> None:
    """Distingue una última valoración requerida de una búsqueda histórica vacía."""
    crawler = _StubCrawler(())

    with pytest.raises(ValueError):
        crawler.get_latest_nav(ISIN)
    assert crawler.get_nav_on_or_before(ISIN, date(2026, 10, 15)) is None


@pytest.mark.parametrize("target_date", ["2026-10-14", None, FETCHED_AT])
def test_consulta_historica_rechaza_un_limite_que_no_es_una_fecha(target_date: object) -> None:
    """Un texto, un nulo o un instante no sustituyen una fecha de valoración.

    Args:
        target_date: Valor inválido usado como límite.
    """
    with pytest.raises(ValueError):
        _StubCrawler().get_nav_on_or_before(ISIN, target_date=target_date)


@pytest.mark.parametrize("historical", [False, True])
def test_un_fallo_del_proveedor_no_equivale_a_una_consulta_sin_resultados(historical: bool) -> None:
    """Ambas consultas comunican la imposibilidad de obtener los datos.

    Args:
        historical: Indica si se consulta hasta una fecha o la última valoración.
    """
    crawler = _StubCrawler(error=OSError("No se pudo obtener la respuesta."))

    with pytest.raises(OSError):
        if historical:
            crawler.get_nav_on_or_before(ISIN, date(2026, 10, 15))
        else:
            crawler.get_latest_nav(ISIN)
