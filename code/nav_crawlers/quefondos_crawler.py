"""Consulta la ficha de Quefondos y construye una tupla de valoraciones NavQuote."""

from datetime import date, datetime, timezone
from decimal import Decimal
from html.parser import HTMLParser
import json
import re
from urllib.request import Request, urlopen

from models.nav_quote import NavQuote
from nav_crawlers.nav_crawler import NavCrawler


class _PageText(HTMLParser):
    """Extrae texto visible y conserva los scripts aparte, sin ejecutarlos."""

    def __init__(self) -> None:
        """Prepara la acumulación de texto y el seguimiento de zonas excluidas."""
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.scripts: list[str] = []
        self.ignored_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Registra etiquetas cuyo contenido no pertenece a la ficha visible.

        Args:
            tag: Nombre de la etiqueta abierta.
            attrs: Atributos HTML, que no se utilizan para extraer el texto.
        """
        if tag in {"head", "script", "style"}:
            self.ignored_tags.append(tag)

    def handle_endtag(self, tag: str) -> None:
        """Reanuda la lectura al cerrar una zona excluida.

        Args:
            tag: Nombre de la etiqueta cerrada.
        """
        if self.ignored_tags and self.ignored_tags[-1] == tag:
            self.ignored_tags.pop()

    def handle_data(self, data: str) -> None:
        """Separa el texto visible y los datos contenidos en scripts.

        Args:
            data: Texto recibido del analizador HTML.
        """
        if not self.ignored_tags:
            self.parts.append(data)
        elif self.ignored_tags[-1] == "script":
            self.scripts.append(data)


class QuefondosCrawler(NavCrawler):
    """Descarga y parsea la ficha; hereda la selección de valoraciones de NavCrawler.

    La serie histórica contiene puntos mensuales y la última valoración; no
    garantiza un histórico diario completo.
    """

    def _fetch_data(self, isin: str, *, timeout: float = 30.0) -> tuple[NavQuote, ...]:
        """Descarga y parsea la ficha, comprueba el ISIN y fecha la recogida.

        Args:
            isin: Identificador del fondo con el formato de un ISIN.
            timeout: Tiempo máximo de espera de las operaciones de red, en segundos.

        Returns:
            Tupla de valoraciones del fondo con el instante de recogida en UTC.

        Raises:
            ValueError: Si el ISIN es inválido, no coincide o la ficha es inválida.
            urllib.error.URLError: Si falla la conexión o la respuesta HTTP.
            OSError: Si falla la lectura de la respuesta o se agota la espera.
            UnicodeError: Si no se puede decodificar el HTML.
        """
        if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin) is None:
            raise ValueError(f"Formato de ISIN inválido: {isin}.")
        url = f"https://www.quefondos.com/es/fondos/ficha/index.html?isin={isin}"
        request = Request(url, headers={"User-Agent": "fund-nav-fetcher/0.1"})
        with urlopen(request, timeout=timeout) as response:
            content = response.read()
            fetched_at = datetime.now(timezone.utc)
            encoding = response.headers.get_content_charset() or "utf-8"
        html = content.decode(encoding)
        return self._parse_page(html, isin=isin, fetched_at=fetched_at)

    @staticmethod
    def _parse_fund_details(text: str) -> tuple[str, str]:
        """Lee el ISIN y la divisa del texto visible de la ficha.

        Args:
            text: Texto visible de la ficha, con los espacios normalizados.

        Returns:
            ISIN y divisa publicados.

        Raises:
            ValueError: Si falta el ISIN o la divisa o su formato es inválido.
        """
        isin_match = re.search(r"\bISIN:\s*([A-Z]{2}[A-Z0-9]{9}[0-9])\b", text)
        if isin_match is None:
            raise ValueError("La ficha no contiene un ISIN válido.")
        currency_match = re.search(r"\bDivisa:\s*([A-Z]{3})\b", text)
        if currency_match is None:
            raise ValueError("La ficha no contiene una divisa válida.")
        return isin_match.group(1), currency_match.group(1)

    @staticmethod
    def _parse_history(scripts: str) -> dict[date, Decimal]:
        """Convierte la serie del gráfico en pares de fecha y valor decimal.

        Args:
            scripts: Contenido de los scripts de la ficha, sin ejecutarlos.

        Returns:
            Fechas y valores, sin puntos nulos ni fechas duplicadas.

        Raises:
            ValueError: Si la serie está ausente o contiene datos inválidos o incoherentes.
        """
        series = re.findall(r"\bvar\s+fondo\s*=\s*(\[.*?\])\s*;", scripts, re.DOTALL)
        if len(series) != 1:
            raise ValueError("No se encuentra una única serie histórica del fondo.")
        try:
            points = json.loads(series[0], parse_float=Decimal, parse_int=Decimal)
        except json.JSONDecodeError as error:
            raise ValueError("La serie histórica de Quefondos no tiene un formato válido.") from error

        values_by_date: dict[date, Decimal] = {}
        for point in points:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError("Cada punto histórico debe contener una fecha y un valor.")
            date_text, nav_value = point
            if not isinstance(date_text, str):
                raise ValueError("La fecha de un punto histórico debe ser texto.")
            nav_date = datetime.strptime(date_text, "%m/%d/%Y").date()
            if nav_value is None:
                continue
            if (
                not isinstance(nav_value, Decimal)
                or not nav_value.is_finite()
                or nav_value <= 0
            ):
                raise ValueError("El valor histórico debe ser un número decimal positivo y finito.")
            if nav_date in values_by_date and values_by_date[nav_date] != nav_value:
                raise ValueError("La serie histórica contiene valores distintos para una misma fecha.")
            values_by_date[nav_date] = nav_value
        return values_by_date


    @staticmethod
    def _parse_page(
        html: str, *, isin: str, fetched_at: datetime
    ) -> tuple[NavQuote, ...]:
        """Construye las valoraciones publicadas en la serie del gráfico.

        Lee el ISIN y la divisa de la ficha y los valores solo del gráfico.
        No ejecuta JavaScript. La serie es mensual, sin garantía de histórico diario.

        Args:
            html: HTML de la ficha publicada por Quefondos.
            isin: ISIN solicitado, que debe coincidir con el publicado en la ficha.
            fetched_at: Instante en UTC generado al descargar la respuesta.

        Returns:
            Tupla de NavQuote sin fechas duplicadas y sin orden garantizado.
            Devuelve () si la serie válida no contiene puntos con valor.

        Raises:
            ValueError: Si los datos de la ficha o la serie están ausentes, son
                inválidos o incoherentes.
        """
        parser = _PageText()
        parser.feed(html)
        parser.close()
        visible_text = " ".join(parser.parts)
        text = " ".join(visible_text.split())
        scripts = "\n".join(parser.scripts)

        published_isin, currency = QuefondosCrawler._parse_fund_details(text)
        if published_isin != isin:
            raise ValueError(f"La ficha no identifica el ISIN solicitado: {isin}.")
        values_by_date = QuefondosCrawler._parse_history(scripts)
        quotes = []
        for nav_date, nav_value in values_by_date.items():
            quote = NavQuote(
                isin=isin,
                nav_value=nav_value,
                nav_date=nav_date,
                currency=currency,
                fetched_at=fetched_at,
            )
            quotes.append(quote)
        return tuple(quotes)
