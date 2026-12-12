"""Arranca el recolector periódico y coordina su parada en desarrollo y Docker."""

import signal
from threading import Event
from types import FrameType

import psycopg

from database.postgres import Postgres
from nav_crawlers.quefondos_crawler import QuefondosCrawler
from services.data_service import DataService
from services.nav_collector import NavCollector
from utils.configuration import Configuration, ConfigurationError
from utils.custom_logging import get_logger


logger = get_logger(__name__)


def run() -> None:
    """Ejecuta una ronda inmediata y espera el intervalo entre rondas.

    Usa una conexión nueva por ronda y la cierra antes de esperar. SIGINT y
    SIGTERM interrumpen la espera y detienen la recogida entre consultas. Una
    operación de red en curso conserva su timeout; no se cancela a la fuerza.
    Los errores de PostgreSQL y los inesperados se registran por separado y
    permiten reintentar en la próxima ronda, con una conexión nueva.

    Raises:
        OSError: Si no puede leerse el fichero de configuración.
        ConfigurationError: Si faltan parámetros o el intervalo no es positivo.
        ValueError: Si se ejecuta fuera del hilo principal.
    """
    config = Configuration()
    interval = config.get("collection.interval_seconds", cast=int, required=True)
    if interval <= 0:
        raise ConfigurationError("collection.interval_seconds debe ser positivo.")
    schema = config.get("database.schema", cast=str, required=True)
    connection_parameters = {
        "host": config.get("database.host", required=True),
        "port": config.get("database.port", cast=int, required=True),
        "dbname": config.get("database.name", required=True),
        "user": config.get("database.username", env_var="BBDD_BOT_USERNAME", required=True),
        "password": config.get("database.password", env_var="BBDD_BOT_PASSWORD", required=True),
        "sslmode": config.get("database.sslmode", required=True),
        "connect_timeout": config.get("database.connect_timeout", cast=int, required=True),
        "options": "-c statement_timeout=30000 -c lock_timeout=5000",
    }
    crawlers = {"quefondos": QuefondosCrawler()}
    stop_event = Event()

    def request_stop(signum: int, frame: FrameType | None) -> None:
        """Señala la parada sin iniciar operaciones desde el manejador.

        Args:
            signum: Señal de terminación recibida.
            frame: Marco de ejecución interrumpido, o None.
        """
        stop_event.set()

    previous_sigint = signal.signal(signal.SIGINT, request_stop)
    previous_sigterm = signal.signal(signal.SIGTERM, request_stop)
    logger.info(f"Recolector iniciado en {config.environment.value}; espera entre rondas: {interval} s.")
    try:
        while not stop_event.is_set():
            postgres = None
            try:
                postgres = Postgres(**connection_parameters)
                data_service = DataService(postgres, schema=schema)
                collector = NavCollector(data_service, crawlers, stop_event=stop_event)
                collector.collect_once()
            except psycopg.Error as error:
                # Los mensajes del controlador pueden contener datos de conexión.
                logger.error(f"Ronda interrumpida por un fallo de PostgreSQL ({type(error).__name__}).")
            except Exception:
                logger.exception("Ronda interrumpida por un error inesperado.")
            finally:
                if postgres is not None:
                    postgres.close()
            stop_event.wait(interval)
    finally:
        signal.signal(signal.SIGINT, previous_sigint)
        signal.signal(signal.SIGTERM, previous_sigterm)
    logger.info("Recolector detenido.")
