"""Base para consultar proveedores web y seleccionar valores liquidativos por fecha."""

from abc import ABC, abstractmethod
from datetime import date, datetime

from models.nav_quote import NavQuote


class NavCrawler(ABC):
    """Define un recolector web de valores liquidativos para un proveedor concreto.

    Cada proveedor implementa únicamente _fetch_data para consultar su fuente y
    devolver una tupla de NavQuote. Los métodos públicos seleccionan y devuelven
    uno de esos objetos, sin admitir fechas posteriores al día de recogida UTC.
    No realizan escrituras ni planifican ejecuciones.
    """

    def get_latest_nav(self, isin: str, *, timeout: float = 30.0) -> NavQuote:
        """Obtiene los datos del proveedor y selecciona la última valoración.

        Args:
            isin: Identificador del fondo, con el formato de un ISIN.
            timeout: Tiempo máximo de espera de las operaciones de red, en segundos.

        Returns:
            Valoración publicada e instante real de recepción en UTC.

        Raises:
            ValueError: Si el ISIN o los datos publicados no son válidos.
            urllib.error.URLError: Si falla la conexión o la respuesta HTTP.
            OSError: Si falla la lectura de la respuesta o se agota la espera.
            UnicodeError: Si no se puede decodificar la respuesta del proveedor.
        """
        quotes = self._fetch_data(isin, timeout=timeout)
        latest = self._select_latest(quotes)
        if latest is None:
            raise ValueError("El proveedor no ofrece valoraciones válidas.")
        return latest

    def get_nav_on_or_before(
        self, isin: str, target_date: date, *, timeout: float = 30.0
    ) -> NavQuote | None:
        """Consulta una vez y selecciona el último punto hasta una fecha inclusive.

        La selección utiliza los puntos disponibles que devuelve el proveedor.
        No garantiza que su histórico cubra todos los días.

        Args:
            isin: ISIN del fondo que se desea consultar.
            target_date: Fecha de valoración límite, incluida en la consulta.
            timeout: Tiempo máximo de espera de las operaciones de red, en segundos.

        Returns:
            Valoración publicada más reciente hasta el límite, o None si no hay
            puntos con valor hasta esa fecha en el histórico disponible.

        Raises:
            ValueError: Si la fecha, el ISIN o los datos del proveedor son inválidos.
            urllib.error.URLError: Si falla la conexión o la respuesta HTTP.
            OSError: Si falla la lectura de la respuesta o se agota la espera.
            UnicodeError: Si no se puede decodificar la respuesta del proveedor.
        """
        if not isinstance(target_date, date) or isinstance(target_date, datetime):
            raise ValueError("La fecha límite debe ser un date, sin hora.")
        quotes = self._fetch_data(isin, timeout=timeout)
        return self._select_latest(quotes, target_date)

    @staticmethod
    def _select_latest(
        quotes: tuple[NavQuote, ...], target_date: date = date.max
    ) -> NavQuote | None:
        """Selecciona la fecha más reciente hasta el día de recogida UTC inclusive.

        Args:
            quotes: Valoraciones con instante de recogida en UTC.
            target_date: Límite adicional inclusivo para consultas históricas.

        Returns:
            Última valoración admisible o None si no hay ninguna.
        """
        candidates = [
            quote for quote in quotes
            if quote.nav_date <= target_date and quote.nav_date <= quote.fetched_at.date()
        ]
        return max(candidates, key=lambda quote: quote.nav_date, default=None)

    @abstractmethod
    def _fetch_data(self, isin: str, *, timeout: float = 30.0) -> tuple[NavQuote, ...]:
        """Consulta al proveedor y construye una colección fija de valoraciones.

        Args:
            isin: ISIN del fondo que debe identificar la respuesta.
            timeout: Tiempo máximo de espera de las operaciones de red, en segundos.

        Returns:
            Tupla de NavQuote del ISIN solicitado, sin fechas duplicadas y en
            cualquier orden. Cada valoración conserva su valor Decimal positivo
            y finito, fecha publicada, divisa e instante de recogida en UTC.
            Una respuesta válida sin valoraciones devuelve la tupla vacía ().

        Raises:
            ValueError: Si el ISIN o los datos publicados son inválidos o incoherentes.
            OSError: Si falla la consulta de red o se agota la espera.
        """
        raise NotImplementedError
