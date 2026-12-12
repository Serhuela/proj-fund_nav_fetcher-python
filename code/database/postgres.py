"""Conexión PostgreSQL compartida, sin confirmaciones implícitas de escrituras."""

from typing import Any

import psycopg
from psycopg.abc import Params, Query
from psycopg.rows import dict_row

from utils.custom_logging import get_logger


logger = get_logger(__name__)


class Postgres:
    """Ejecuta SQL en una conexión transaccional de uso secuencial.

    La composición crea y cierra esta instancia; DataService decide cuándo
    confirmar o revertir. No compartirla entre operaciones concurrentes ni
    acumular escrituras ajenas antes de invocar el servicio.
    """

    def __init__(self, conninfo: str = "", **parameters: Any) -> None:
        """Abre la conexión con parámetros de Psycopg y fuerza autocommit=False.

        Las credenciales se reciben del llamador, nunca se registran. Los errores
        de conexión se propagan como excepciones de Psycopg.

        Args:
            conninfo: Cadena de conexión admitida por Psycopg; puede quedar vacía
                si el destino se proporciona mediante parameters.
            **parameters: Parámetros de conexión, incluidas las credenciales.
                autocommit se fija en False aunque se reciba otro valor.

        Raises:
            psycopg.Error: Si falla la apertura de la conexión.
        """
        parameters["autocommit"] = False
        logger.debug("Abriendo conexión PostgreSQL transaccional.")
        try:
            self._connection = psycopg.connect(conninfo, **parameters)
        except psycopg.Error as error:
            # El mensaje del controlador puede incluir credenciales o el DSN.
            logger.error("No se pudo abrir la conexión PostgreSQL (%s).", type(error).__name__)
            raise
        logger.debug("Conexión PostgreSQL abierta.")

    def execute(self, query: Query, parameters: Params | None = None) -> dict[str, Any] | None:
        """Ejecuta SQL parametrizado y devuelve la primera fila, si la hay.

        Cierra el cursor, pero no la conexión ni la transacción. Esta primitiva
        sirve para operaciones sin resultado o con una sola fila; no es una API
        de listado. Propaga los errores de Psycopg al repositorio o servicio.

        Args:
            query: Consulta SQL o composición de Psycopg.
            parameters: Valores parametrizados, o None si no hay parámetros.

        Returns:
            Primera fila como mapa, o None si no hay resultado o filas.

        Raises:
            psycopg.Error: Si falla la ejecución de la consulta.
        """
        logger.debug("Ejecutando consulta PostgreSQL sin confirmar la transacción.")
        with self._connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(query, parameters)
            return cursor.fetchone() if cursor.description is not None else None

    def fetch_all(self, query: Query, parameters: Params | None = None) -> list[dict[str, Any]]:
        """Ejecuta una consulta sin cerrar la transacción y materializa sus filas.

        Args:
            query: Consulta SQL o composición de Psycopg que devuelve filas.
            parameters: Valores parametrizados, o None si no hay parámetros.

        Returns:
            Lista de filas como mapas; queda vacía si la consulta no obtiene filas.

        Raises:
            psycopg.Error: Si falla la consulta o no ofrece un resultado consultable.
        """
        logger.debug("Consultando filas PostgreSQL.")
        with self._connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(query, parameters)
            return cursor.fetchall()

    def execute_script(self, query: str) -> None:
        """Ejecuta un script SQL sin confirmar la transacción actual.

        Args:
            query: SQL de confianza ya compuesto, sin valores por interpolar.

        Raises:
            psycopg.Error: Si falla alguna sentencia del script.
        """
        logger.debug("Ejecutando script SQL PostgreSQL.")
        with self._connection.cursor() as cursor:
            cursor.execute(query)

    def copy_rows(self, query: Query, rows: Any) -> None:
        """Copia filas preparadas mediante COPY sin confirmar la transacción.

        Args:
            query: Sentencia COPY FROM STDIN o composición equivalente de Psycopg.
            rows: Iterable de filas con valores en el orden del destino.

        Raises:
            psycopg.Error: Si falla el protocolo COPY o la adaptación de los datos.
        """
        logger.debug("Importando filas PostgreSQL mediante COPY.")
        with self._connection.cursor() as cursor:
            with cursor.copy(query) as copy:
                for row in rows:
                    copy.write_row(row)

    def commit(self) -> None:
        """Confirma la transacción actual; propaga errores de Psycopg."""
        self._connection.commit()
        logger.debug("Transacción PostgreSQL confirmada.")

    def rollback(self) -> None:
        """Revierte la transacción actual; propaga errores de Psycopg."""
        self._connection.rollback()
        logger.debug("Transacción PostgreSQL revertida.")

    def close(self) -> None:
        """Cierra la conexión sin confirmar cambios pendientes; es idempotente."""
        self._connection.close()
        logger.debug("Conexión PostgreSQL cerrada.")
