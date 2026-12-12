"""Inserción de fondos y conversión de sus filas al modelo Fund."""

from collections.abc import Iterable
from itertools import groupby
from pathlib import Path

from psycopg import errors, sql

from database.postgres import Postgres
from models.collection_target import CollectionSource, CollectionTarget
from models.data_source import DataSource
from models.fund import Fund
from models.fund_source import FundSource
from repositories.repository import Repository
from utils.custom_logging import get_logger


logger = get_logger(__name__)


class DuplicateFundError(ValueError):
    """El ISIN ya pertenece a un fondo persistido."""


class FundsRepository(Repository):
    """Conoce la tabla funds; deja la transacción en manos de DataService."""

    TABLE_NAME = "funds"
    SQL_FILE = Path(__file__).resolve().parents[2] / "data_model" / "01_funds.sql"
    IMPORT_KEYS = ("isin",)
    IMPORT_COLUMNS = frozenset({"isin", "name", "currency", "active"})

    def __init__(self, postgres: Postgres, *, schema: str) -> None:
        """Delega en la base usando la tabla y el script declarados por este hijo.

        Args:
            postgres: Conexión compartida, sin transferir su ciclo de vida.
            schema: Nombre literal del esquema que contiene funds.

        Raises:
            ValueError: Si el esquema o los metadatos declarados son inválidos.
        """
        super().__init__(postgres, schema=schema)

    def create(self, isin: str, name: str, currency: str) -> Fund:
        """Inserta un fondo activo y devuelve su ID y valores persistidos.

        Args:
            isin: Identificador único del fondo; PostgreSQL valida su formato.
            name: Nombre del fondo, que no puede quedar vacío.
            currency: Código de tres letras mayúsculas de la divisa del NAV.

        Returns:
            Fondo insertado, con ID generado y estado activo. La transacción
            queda pendiente de confirmación por el servicio.

        Raises:
            DuplicateFundError: Si se repite el ISIN.
            RuntimeError: Si INSERT RETURNING no devuelve la fila esperada.
            psycopg.Error: Ante otras restricciones o errores de persistencia.
        """
        query = sql.SQL(
            "INSERT INTO {} (isin, name, currency) VALUES (%s, %s, %s) "
            "RETURNING id, isin, name, currency, active"
        ).format(self._table)
        logger.debug("Insertando fondo; la confirmación corresponde al servicio.")
        try:
            row = self._postgres.execute(query, (isin, name, currency))
        except errors.UniqueViolation as error:
            if error.diag.constraint_name != "funds_isin_key":
                raise
            raise DuplicateFundError("Ya existe un fondo con ese ISIN.") from None
        if row is None:
            raise RuntimeError("El alta no devolvió el fondo persistido.")
        return Fund(**row)

    def find_id_by_isin(self, isin: str) -> int | None:
        """Busca un fondo reutilizando la consulta en bloque con un único ISIN.

        Args:
            isin: Clave que identifica el fondo en la carga.

        Returns:
            Identificador existente, o None si no se encuentra.

        Raises:
            psycopg.Error: Si falla la consulta.
        """
        fund_ids = self.find_ids_by_isins([isin])
        return fund_ids.get(isin)

    def find_ids_by_isins(self, isins: Iterable[str]) -> dict[str, int]:
        """Busca los identificadores de varios fondos en una sola consulta.

        Args:
            isins: ISIN de los fondos que se quieren resolver.

        Returns:
            Mapa de ISIN a ID, sin las referencias inexistentes. Si la entrada
            está vacía, devuelve un mapa vacío sin consultar PostgreSQL.

        Raises:
            psycopg.Error: Si falla la consulta.
        """
        requested_isins = list(isins)
        if not requested_isins:
            return {}
        query = sql.SQL("SELECT isin, id FROM {} WHERE isin = ANY(%s)").format(self._table)
        rows = self._postgres.fetch_all(query, (requested_isins,))
        return {row["isin"]: row["id"] for row in rows}

    def get_collection_targets(self) -> tuple[CollectionTarget, ...]:
        """Lista fondos con rutas activas y su última fecha guardada.

        Ordena los fondos por ID y sus rutas por prioridad e ID de asociación.
        Selecciona explícitamente los datos del fondo, la asociación y el
        proveedor que se utilizan para construir los objetos de cada ruta.

        Returns:
            Fondos activos con asociaciones y proveedores activos. La última
            fecha es None si el fondo todavía no tiene valoraciones.

        Raises:
            psycopg.Error: Si falla la consulta. No cierra su transacción.
        """
        query = sql.SQL("""
            SELECT
                fund.id AS fund_id,
                fund.isin,
                fund.name AS fund_name,
                fund.currency,
                fund.active AS fund_active,
                fund_source.id AS fund_source_id,
                fund_source.external_id,
                fund_source.nav_url,
                fund_source.priority,
                fund_source.active AS fund_source_active,
                source.id AS source_id,
                source.code AS source_code,
                source.name AS source_name,
                source.base_url,
                source.active AS source_active,
                (SELECT max(nav.nav_date)
                 FROM {navs} AS nav
                 WHERE nav.fund_id = fund.id) AS latest_nav_date
            FROM {funds} AS fund
            INNER JOIN {associations} AS fund_source ON fund_source.fund_id = fund.id
            INNER JOIN {sources} AS source ON source.id = fund_source.source_id
            WHERE fund.active AND fund_source.active AND source.active
            ORDER BY fund.id, fund_source.priority, fund_source.id
        """).format(
            funds=self._table,
            associations=sql.Identifier(self._schema, "fund_sources"),
            sources=sql.Identifier(self._schema, "data_sources"),
            navs=sql.Identifier(self._schema, "fund_navs"),
        )
        rows = self._postgres.fetch_all(query)
        targets = []
        for _, fund_rows in groupby(rows, key=lambda row: row["fund_id"]):
            fund_rows = list(fund_rows)
            first_row = fund_rows[0]
            fund = Fund(
                id=first_row["fund_id"],
                isin=first_row["isin"],
                name=first_row["fund_name"],
                currency=first_row["currency"],
                active=first_row["fund_active"],
            )
            sources = []
            for row in fund_rows:
                association = FundSource(
                    id=row["fund_source_id"],
                    fund_id=fund.id,
                    source_id=row["source_id"],
                    external_id=row["external_id"],
                    nav_url=row["nav_url"],
                    priority=row["priority"],
                    active=row["fund_source_active"],
                )
                source = DataSource(
                    id=row["source_id"],
                    code=row["source_code"],
                    name=row["source_name"],
                    base_url=row["base_url"],
                    active=row["source_active"],
                )
                sources.append(CollectionSource(association=association, source=source))
            targets.append(CollectionTarget(
                fund=fund,
                sources=tuple(sources),
                latest_nav_date=first_row["latest_nav_date"],
            ))
        return tuple(targets)
