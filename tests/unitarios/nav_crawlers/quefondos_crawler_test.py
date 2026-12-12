"""Pruebas unitarias de code/nav_crawlers/quefondos_crawler.py.

Compara la obtención completa con la captura real del 20/10/2026 y sus 121
valoraciones de referencia. Comprueba identidad, divisa, fechas, precisión,
recogida UTC y los casos de datos vacíos, respuesta inválida o fallo de red.
Solo simula HTTP: no prueba auxiliares privados ni accede a la web o a PostgreSQL.
"""

import csv
from datetime import date, datetime, timezone
from decimal import Decimal
from email.message import Message
from pathlib import Path
from unittest.mock import MagicMock, Mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from models.nav_quote import NavQuote
from nav_crawlers import quefondos_crawler


ISIN = "ES0152769032"
FIXTURES = Path(__file__).parent / "fixtures"
HTML_BYTES = (FIXTURES / "quefondos.html").read_bytes()
HTML_TEXT = HTML_BYTES.decode("utf-8")
GRAPH_DECLARATION = next(
    line for line in HTML_TEXT.splitlines() if line.strip().startswith("var fondo =")
)


@pytest.fixture
def http_response(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Responde con la captura guardada sin sustituir el parseo del crawler.

    Args:
        monkeypatch: Sustituciones temporales de pytest.

    Returns:
        Respuesta HTTP cuyo cuerpo puede modificarse en memoria para cada caso.
    """
    response = MagicMock()
    response.headers = Message()
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.read.return_value = HTML_BYTES
    response.__enter__.return_value = response
    monkeypatch.setattr(quefondos_crawler, "urlopen", Mock(return_value=response))
    return response


def test_obtiene_todas_las_valoraciones_de_la_pagina_capturada(
    http_response: MagicMock,
) -> None:
    """Exige los 121 pares conocidos, con su precisión y metadatos correctos.

    Args:
        http_response: Captura real servida como respuesta HTTP sin acceso a red.
    """
    with (FIXTURES / "quefondos_valoraciones.csv").open(encoding="utf-8", newline="") as csv_file:
        expected_values = {
            date.fromisoformat(row["nav_date"]): row["nav_value"]
            for row in csv.DictReader(csv_file)
        }

    before = datetime.now(timezone.utc)
    quotes = quefondos_crawler.QuefondosCrawler()._fetch_data(ISIN)
    after = datetime.now(timezone.utc)

    request = quefondos_crawler.urlopen.call_args.args[0]
    assert parse_qs(urlsplit(request.full_url).query)["isin"] == [ISIN]
    assert isinstance(quotes, tuple)
    assert len(quotes) == 121
    assert {quote.nav_date: str(quote.nav_value) for quote in quotes} == expected_values
    for quote in quotes:
        assert isinstance(quote, NavQuote)
        assert isinstance(quote.nav_value, Decimal)
        assert quote.isin == ISIN
        assert quote.currency == "EUR"
        assert before <= quote.fetched_at <= after
        assert quote.fetched_at.utcoffset().total_seconds() == 0


def test_los_valores_proceden_del_grafico_y_no_del_resumen_visible(
    http_response: MagicMock,
) -> None:
    """Un resumen visible diferente no modifica las valoraciones del gráfico.

    Args:
        http_response: Respuesta cuya copia del resumen se altera en memoria.
    """
    html = HTML_TEXT.replace("44,934900 EUR", "999,000000 USD")
    http_response.read.return_value = html.encode("utf-8")

    quotes = quefondos_crawler.QuefondosCrawler()._fetch_data(ISIN)
    values = {quote.nav_date: quote.nav_value for quote in quotes}

    assert values[date(2026, 10, 16)] == Decimal("44.934900")
    assert all(quote.currency == "EUR" for quote in quotes)


def test_rechaza_una_pagina_de_otro_fondo(http_response: MagicMock) -> None:
    """No entrega valoraciones de otro ISIN aunque la página sea válida.

    Args:
        http_response: Respuesta cuya copia identifica un fondo distinto.
    """
    http_response.read.return_value = HTML_TEXT.replace(ISIN, "ES0123456789").encode("utf-8")

    with pytest.raises(ValueError):
        quefondos_crawler.QuefondosCrawler()._fetch_data(ISIN)


@pytest.mark.parametrize("label", ["ISIN: ", "Divisa: "], ids=["sin_isin", "sin_divisa"])
def test_rechaza_una_pagina_sin_datos_identificativos(
    http_response: MagicMock, label: str
) -> None:
    """No supone la identidad o la divisa cuando faltan en la respuesta.

    Args:
        http_response: Respuesta controlada del proveedor.
        label: Dato identificativo que se elimina de la copia de la página.
    """
    http_response.read.return_value = HTML_TEXT.replace(label, "Dato ausente: ").encode("utf-8")

    with pytest.raises(ValueError):
        quefondos_crawler.QuefondosCrawler()._fetch_data(ISIN)


def test_una_serie_ausente_es_un_error(http_response: MagicMock) -> None:
    """No confunde la serie de la categoría con la serie del fondo solicitada.

    Args:
        http_response: Respuesta cuya copia no contiene la serie del fondo.
    """
    html = HTML_TEXT.replace(GRAPH_DECLARATION, "")
    http_response.read.return_value = html.encode("utf-8")

    with pytest.raises(ValueError):
        quefondos_crawler.QuefondosCrawler()._fetch_data(ISIN)


def test_una_serie_valida_vacia_devuelve_tupla_vacia(http_response: MagicMock) -> None:
    """Distingue una gráfica sin datos de una respuesta que no se puede interpretar.

    Args:
        http_response: Respuesta cuya serie se vacía sin modificar el resto.
    """
    html = HTML_TEXT.replace(GRAPH_DECLARATION, "var fondo = [];")
    http_response.read.return_value = html.encode("utf-8")

    assert quefondos_crawler.QuefondosCrawler()._fetch_data(ISIN) == ()


@pytest.mark.parametrize(
    "history",
    [
        pytest.param("[contenido ilegible]", id="serie_ilegible"),
        pytest.param('[["02/31/2026", 44.5]]', id="fecha_imposible"),
        pytest.param(
            '[["09/30/2026", 44.5], ["09/30/2026", 44.6]]',
            id="valores_contradictorios",
        ),
    ],
)
def test_una_serie_invalida_es_un_error(http_response: MagicMock, history: str) -> None:
    """No devuelve datos parciales cuando la serie es ilegible o contradictoria.

    Args:
        http_response: Respuesta controlada del proveedor.
        history: Serie inválida que sustituye a la original en memoria.
    """
    html = HTML_TEXT.replace(GRAPH_DECLARATION, f"var fondo = {history};")
    http_response.read.return_value = html.encode("utf-8")

    with pytest.raises(ValueError):
        quefondos_crawler.QuefondosCrawler()._fetch_data(ISIN)


def test_omite_puntos_nulos_y_reune_duplicados_identicos(http_response: MagicMock) -> None:
    """Entrega una valoración por fecha sin inventar valores para los puntos nulos.

    Args:
        http_response: Respuesta cuya serie contiene duplicados idénticos y un nulo.
    """
    history = '[["09/30/2026", 44.542567], ["09/30/2026", 44.542567], ["10/16/2026", null]]'
    html = HTML_TEXT.replace(GRAPH_DECLARATION, f"var fondo = {history};")
    http_response.read.return_value = html.encode("utf-8")

    quotes = quefondos_crawler.QuefondosCrawler()._fetch_data(ISIN)

    assert len(quotes) == 1
    assert quotes[0].nav_date == date(2026, 9, 30)
    assert quotes[0].nav_value == Decimal("44.542567")


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(TimeoutError("Espera agotada."), id="timeout"),
        pytest.param(
            HTTPError("https://www.quefondos.com", 503, "No disponible", {}, None),
            id="http_503",
        ),
    ],
)
def test_un_fallo_de_descarga_no_equivale_a_una_serie_vacia(
    monkeypatch: pytest.MonkeyPatch, error: OSError
) -> None:
    """Comunica el fallo en lugar de simular una recogida correcta sin datos.

    Args:
        monkeypatch: Sustituciones temporales de pytest.
        error: Fallo HTTP o agotamiento de la espera durante la descarga.
    """
    monkeypatch.setattr(quefondos_crawler, "urlopen", Mock(side_effect=error))

    with pytest.raises(OSError):
        quefondos_crawler.QuefondosCrawler()._fetch_data(ISIN)
