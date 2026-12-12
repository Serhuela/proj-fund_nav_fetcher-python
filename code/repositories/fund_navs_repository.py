"""Repositorio de los valores liquidativos y su SQL de referencia."""

from datetime import date
from pathlib import Path

from psycopg import sql

from models.fund_nav import FundNav
from repositories.repository import Repository


class FundNavsRepository(Repository):
    """Declara fund_navs y hereda las operaciones comunes sin confirmar cambios."""

    TABLE_NAME = "fund_navs"
    SQL_FILE = Path(__file__).resolve().parents[2] / "data_model" / "04_fund_navs.sql"
    IMPORT_KEYS = ("fund_id", "nav_date")
    IMPORT_COLUMNS = frozenset({
        "fund_id", "nav_date", "nav_value", "fund_source_id", "fetched_at",
    })

    def insert_if_absent(self, nav: FundNav) -> bool:
        """Inserta sin sustituir otra valoración del mismo fondo y fecha.

        Args:
            nav: Valoración con su procedencia e instante de recogida.

        Returns:
            True si se inserta; False si la clave fondo-fecha ya existe.

        Raises:
            psycopg.Error: Si falla la escritura o una restricción distinta
                del conflicto fondo-fecha. No confirma la transacción.
        """
        query = sql.SQL("""
            INSERT INTO {} (fund_id, nav_date, nav_value, fund_source_id, fetched_at)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (fund_id, nav_date) DO NOTHING
            RETURNING fund_id
        """).format(self._table)
        row = self._postgres.execute(query, (
            nav.fund_id, nav.nav_date, nav.nav_value, nav.fund_source_id, nav.fetched_at,
        ))
        return row is not None

    def find(self, fund_id: int, nav_date: date) -> FundNav | None:
        """Busca la valoración ya guardada para un fondo y fecha.

        Args:
            fund_id: Identificador del fondo.
            nav_date: Fecha de valoración publicada.

        Returns:
            Valoración persistida, o None si no existe.

        Raises:
            psycopg.Error: Si falla la consulta. No cierra su transacción.
        """
        query = sql.SQL("""
            SELECT fund_id, nav_date, nav_value, fund_source_id, fetched_at
            FROM {} WHERE fund_id = %s AND nav_date = %s
        """).format(self._table)
        row = self._postgres.execute(query, (fund_id, nav_date))
        if row is None:
            return None

        return FundNav(
            fund_id=row["fund_id"],
            nav_date=row["nav_date"],
            nav_value=row["nav_value"],
            fund_source_id=row["fund_source_id"],
            fetched_at=row["fetched_at"],
        )
