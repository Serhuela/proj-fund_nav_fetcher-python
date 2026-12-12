"""Coordina una ronda de consulta de proveedores y guardado de valoraciones."""

from collections.abc import Mapping
from http.client import HTTPException
from threading import Event

from models.collection_target import CollectionSource, CollectionTarget
from models.fund import Fund
from models.nav_quote import NavQuote
from nav_crawlers.nav_crawler import NavCrawler
from services.data_service import DataService
from utils.custom_logging import get_logger


logger = get_logger(__name__)


class NavCollector:
    """Recoge la valoración más reciente de cada fondo usando sus rutas activas."""

    def __init__(
        self,
        data_service: DataService,
        crawlers: Mapping[str, NavCrawler],
        *,
        stop_event: Event | None = None,
    ) -> None:
        """Recibe el acceso a datos, los proveedores y la señal de parada.

        Args:
            data_service: Servicio que lee el catálogo y guarda valoraciones.
            crawlers: Recolectores identificados por el código de data_sources.
                Se consultan sin añadir ni sustituir entradas en el mapa.
            stop_event: Señal compartida para detenerse entre consultas. Si se
                omite, la ronda recorre todos los fondos y proveedores.
        """
        self._data_service = data_service
        self._crawlers = crawlers
        self._stop_event = stop_event if stop_event is not None else Event()

    def collect_once(self) -> None:
        """Lee el catálogo actual y recoge los fondos de forma secuencial.

        Los fallos de un proveedor se registran y permiten continuar. No
        recupera días intermedios ni corrige valoraciones ya guardadas.

        Raises:
            psycopg.Error: Si falla la base de datos; el llamador decide cuándo
                iniciar otra ronda con una conexión nueva.
        """
        targets = self._data_service.get_collection_targets()
        logger.info(f"Iniciando ronda de recogida: {len(targets)} fondo(s).")
        for target in targets:
            if self._stop_event.is_set():
                return
            self._collect_fund(target)
        logger.info("Ronda de recogida finalizada.")

    def _collect_fund(self, target: CollectionTarget) -> None:
        """Consulta todas las rutas y guarda el dato con fecha más reciente.

        Recorre las rutas en el orden recibido (prioridad e ID). En empate de
        fecha conserva la primera. Rechaza ISIN y divisas ajenos antes de elegir.

        Args:
            target: Fondo, rutas ordenadas y última fecha guardada al iniciar
                la ronda. Las fechas anteriores a esta no se guardan.

        Raises:
            psycopg.Error: Si falla el guardado de la valoración seleccionada.
        """
        if target.latest_nav_date is None:
            logger.info(f"Consultando fondo {target.fund.isin}; sin valoraciones guardadas.")
        else:
            logger.info(
                f"Consultando fondo {target.fund.isin}; "
                f"última fecha guardada: {target.latest_nav_date}."
            )
        selection = self._select_latest_quote(target)
        if self._stop_event.is_set():
            return
        if selection is None:
            logger.warning(f"Sin valoraciones disponibles para {target.fund.isin}.")
            return

        selected_quote, selected_source = selection
        logger.info(
            f"Consultas finalizadas para {target.fund.isin}; seleccionado "
            f"{selected_quote.nav_value} {selected_quote.currency}, "
            f"fecha {selected_quote.nav_date}, proveedor {selected_source.source.code}."
        )
        if target.latest_nav_date is not None and selected_quote.nav_date < target.latest_nav_date:
            logger.info(
                f"No se guarda {target.fund.isin}: la fecha recibida "
                f"{selected_quote.nav_date} es anterior a la última guardada, "
                f"{target.latest_nav_date}."
            )
            return
        if self._stop_event.is_set():
            return
        self._data_service.save_nav(target.fund, selected_source.association, selected_quote)

    def _select_latest_quote(
        self, target: CollectionTarget
    ) -> tuple[NavQuote, CollectionSource] | None:
        """Consulta las fuentes y elige la valoración con fecha más reciente.

        Las fuentes llegan ordenadas por prioridad e ID. En empate de fecha
        conserva la primera; una fuente fallida permite consultar las demás.

        Args:
            target: Fondo y fuentes que se deben consultar.

        Returns:
            Valoración elegida y su fuente, o None si no hay datos válidos o
            se señala la parada antes de terminar las consultas.
        """
        selected_quote: NavQuote | None = None
        selected_source: CollectionSource | None = None
        for collection_source in target.sources:
            if self._stop_event.is_set():
                return None
            quote = self._query_source(target.fund, collection_source)
            if quote is None:
                continue
            if selected_quote is None or quote.nav_date > selected_quote.nav_date:
                selected_quote = quote
                selected_source = collection_source

        if selected_quote is None or selected_source is None:
            return None
        return selected_quote, selected_source

    def _query_source(self, fund: Fund, collection_source: CollectionSource) -> NavQuote | None:
        """Consulta un proveedor, comprueba la identidad y registra su resultado.

        Args:
            fund: Fondo cuyo ISIN y divisa debe publicar el proveedor.
            collection_source: Proveedor y asociación de la consulta.

        Returns:
            Valoración recibida, o None si falta el crawler o falla la consulta
            por un error de red, de protocolo HTTP o de datos. Los fallos se
            registran como avisos.
        """
        code = collection_source.source.code
        crawler = self._crawlers.get(code)
        if crawler is None:
            logger.warning(f"Proveedor sin crawler disponible: {code}, fondo {fund.isin}.")
            return None
        logger.info(f"Consultando {fund.isin} en {code}.")
        try:
            quote = crawler.get_latest_nav(fund.isin)
            if quote.isin != fund.isin or quote.currency != fund.currency:
                raise ValueError("El ISIN o la divisa no corresponden al fondo.")
        except (OSError, HTTPException, ValueError) as error:
            logger.warning(
                f"No se pudo consultar {fund.isin} en {code} "
                f"({type(error).__name__})."
            )
            return None
        logger.info(
            f"Recibido de {code} para {fund.isin}: "
            f"{quote.nav_value} {quote.currency}, fecha {quote.nav_date}."
        )
        return quote
