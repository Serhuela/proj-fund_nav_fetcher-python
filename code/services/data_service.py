"""Interfaz de acceso a datos para los bots y coordinación de sus transacciones."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from database.postgres import Postgres
from models.collection_target import CollectionTarget
from models.fund import Fund
from models.fund_nav import FundNav
from models.fund_source import FundSource
from models.nav_quote import NavQuote
from repositories.data_sources_repository import DataSourcesRepository
from repositories.fund_navs_repository import FundNavsRepository
from repositories.fund_sources_repository import FundSourcesRepository
from repositories.funds_repository import FundsRepository
from services.initial_catalog import InitialCatalog
from utils.custom_logging import get_logger


logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class CatalogImportResult:
    """Resumen de filas añadidas y omitidas por conflictos de unicidad."""

    inserted: int
    skipped: int


class DataService:
    """Centraliza las operaciones de base de datos que necesitan los bots.

    Los bots acceden a los datos a través de este servicio, que coordina los
    repositorios y confirma o revierte la transacción de cada operación.
    El llamador proporciona una conexión dedicada, sin escrituras pendientes,
    y se encarga de cerrarla.
    """

    def __init__(self, postgres: Postgres, *, schema: str) -> None:
        """Prepara los repositorios compartiendo conexión y los organiza por tabla.

        Args:
            postgres: Conexión compartida por los repositorios de esta carga.
            schema: Nombre del esquema de destino.

        Raises:
            ValueError: Si el esquema no es válido.
        """
        self._postgres = postgres

        self._funds = FundsRepository(postgres, schema=schema)
        self._data_sources = DataSourcesRepository(postgres, schema=schema)
        self._fund_sources = FundSourcesRepository(postgres, schema=schema)
        self._fund_navs = FundNavsRepository(postgres, schema=schema)

        self._repositories = {
            self._funds.TABLE_NAME: self._funds,
            self._data_sources.TABLE_NAME: self._data_sources,
            self._fund_sources.TABLE_NAME: self._fund_sources,
            self._fund_navs.TABLE_NAME: self._fund_navs,
        }

    def get_collection_targets(self) -> tuple[CollectionTarget, ...]:
        """Obtiene el catálogo de recogida y termina la transacción de lectura.

        Con autocommit=False, Psycopg abre una transacción incluso al ejecutar
        un SELECT. El commit cierra esa lectura antes de consultar las webs;
        no guarda datos nuevos. Si falla, rollback recupera la conexión.

        Returns:
            Fondos y rutas activos, ordenados, con la última fecha guardada.

        Raises:
            psycopg.Error: Si falla la consulta; revierte la transacción.
        """
        try:
            targets = self._funds.get_collection_targets()
            # Cerramos la transacción de lectura antes de las consultas HTTP.
            self._postgres.commit()
        except Exception:
            self._postgres.rollback()
            raise
        return targets

    def save_nav(self, fund: Fund, association: FundSource, quote: NavQuote) -> bool:
        """Guarda una valoración nueva conservando las filas ya existentes.

        Si una fecha guardada presenta un valor distinto, registra la
        discrepancia sin cambiar su valor, procedencia ni instante de recogida.

        Args:
            fund: Fondo al que debe corresponder la valoración externa.
            association: Ruta de la que procede el dato.
            quote: Valoración publicada, con precisión decimal y recogida UTC.

        Returns:
            True si se inserta; False si fondo y fecha ya estaban guardados.

        Raises:
            ValueError: Si el ISIN, la divisa o la asociación no corresponden
                al fondo, o el instante de recogida no tiene zona horaria.
            psycopg.Error: Si falla la persistencia; revierte la transacción.
        """
        if quote.isin != fund.isin or quote.currency != fund.currency:
            raise ValueError("La valoración no corresponde al ISIN y divisa del fondo.")
        if association.fund_id != fund.id:
            raise ValueError("La asociación no pertenece al fondo de la valoración.")
        nav = FundNav(
            fund_id=fund.id,
            nav_date=quote.nav_date,
            nav_value=quote.nav_value,
            fund_source_id=association.id,
            fetched_at=quote.fetched_at,
        )
        try:
            inserted = self._fund_navs.insert_if_absent(nav)
            existing = None if inserted else self._fund_navs.find(fund.id, nav.nav_date)
            self._postgres.commit()
        except Exception:
            self._postgres.rollback()
            raise

        if inserted:
            logger.info(f"Guardado {fund.isin}: {nav.nav_date}, {nav.nav_value} {fund.currency}.")
        elif existing is not None and existing.nav_value != nav.nav_value:
            logger.warning(
                f"Discrepancia en {fund.isin}, {nav.nav_date}: ya exixtía "
                f"{existing.nav_value}, recibido {nav.nav_value}. Se conserva el existente."
            )
        else:
            logger.info(
                f"Sin cambios para {fund.isin}: {nav.nav_date}, "
                f"{nav.nav_value} {fund.currency}; la valoración ya está guardada."
            )
        return inserted

    def import_catalog(
        self,
        table: str,
        columns: Sequence[str],
        rows: Iterable[Sequence[Any]],
    ) -> CatalogImportResult:
        """Importa una tabla sin borrar registros ausentes del fichero de origen.

        Recibe la cabecera y filas ya leídas. Las asociaciones admiten las
        referencias fund_isin y source_code juntas, o los IDs de la base.
        Conserva las filas existentes y cuenta como omitida cualquier fila
        que choque con una clave única, incluidos duplicados de la propia carga.

        Args:
            table: Tabla de catálogo atendida por el servicio.
            columns: Cabecera de la carga, sin la columna id autogenerada.
            rows: Filas con los valores en el orden de la cabecera.

        Returns:
            Recuentos de filas insertadas y omitidas por unicidad.

        Raises:
            ValueError: Si la estructura es inválida o falta una referencia.
            psycopg.Error: Si falla la persistencia o la transacción.
        """
        logger.debug(f"Paso 1/5 de importación en {table}: validando tabla y cabecera.")
        if table not in self._repositories:
            raise ValueError(f"Tabla de catálogo no admitida: {table}.")
        repository = self._repositories[table]
        columns = tuple(columns)
        if (
            not columns
            or any(not isinstance(column, str) or not column.strip() for column in columns)
            or len(set(columns)) != len(columns)
        ):
            raise ValueError("La cabecera necesita nombres únicos y no vacíos.")

        allowed_columns = repository.IMPORT_COLUMNS
        key_columns = repository.IMPORT_KEYS
        external_references = table == "fund_sources" and bool(
            {"fund_isin", "source_code"} & set(columns)
        )
        if external_references:
            allowed_columns = (allowed_columns - {"fund_id", "source_id"}) | {
                "fund_isin", "source_code",
            }
            key_columns = ("fund_isin", "source_code")
        if not set(columns) <= allowed_columns or not set(key_columns) <= set(columns):
            raise ValueError("Columnas inválidas: incluya las claves y no incluya id.")

        logger.debug(f"Paso 2/5 de importación en {table}: preparando y validando las filas.")
        records = []
        for row in rows:
            values = tuple(row)
            if len(values) != len(columns):
                raise ValueError("Cada fila debe tener los valores de la cabecera.")
            record = dict(zip(columns, values))
            records.append(record)
        if not records:
            logger.info(f"Importación de {table} finalizada: carga vacía, 0 filas añadidas y 0 omitidas.")
            return CatalogImportResult(inserted=0, skipped=0)

        logger.info(f"Importando {len(records)} registro(s) en {table}.")
        try:
            if external_references:
                logger.debug(f"Paso 3/5 de importación en {table}: resolviendo referencias en bloque.")
                records = self._resolve_fund_sources(records)
            else:
                logger.debug(
                    f"Paso 3/5 de importación en {table}: resolución de referencias no necesaria."
                )
            logger.debug(f"Paso 4/5 de importación en {table}: insertando registros mediante el repositorio.")
            inserted, skipped = repository.import_records(records)
            logger.debug(f"Paso 5/5 de importación en {table}: confirmando la transacción.")
            self._postgres.commit()
        except Exception:
            logger.debug(f"Revirtiendo la transacción de importación en {table} tras un error.")
            self._postgres.rollback()
            raise

        logger.info(
            f"Importación de {table} confirmada: {inserted} fila(s) añadida(s) "
            f"y {skipped} omitida(s)."
        )
        return CatalogImportResult(inserted=inserted, skipped=skipped)

    def initialize_catalog(
        self, catalog: InitialCatalog,
    ) -> dict[str, CatalogImportResult]:
        """Carga y comprueba el catálogo inicial en una única transacción.

        Args:
            catalog: Fondos, proveedores y asociaciones validados antes del DDL.

        Returns:
            Recuentos de altas y omisiones por tabla.

        Raises:
            ValueError: Si faltan rutas, referencias o los datos no coinciden.
            psycopg.Error: Si falla la lectura, la escritura o la confirmación.
        """
        try:
            funds = self._funds.import_records(catalog.funds)
            sources = self._data_sources.import_records(catalog.sources)
            associations = self._resolve_fund_sources(catalog.routes)
            routes = self._fund_sources.import_records(associations)
            catalog.verify(self._funds.get_collection_targets())
            self._postgres.commit()
        except Exception:
            self._postgres.rollback()
            raise
        return {
            "funds": CatalogImportResult(*funds),
            "data_sources": CatalogImportResult(*sources),
            "fund_sources": CatalogImportResult(*routes),
        }

    def _resolve_fund_sources(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Resuelve las referencias únicas en bloque y prepara las asociaciones.

        Ejecuta una consulta para los fondos y otra para los proveedores.
        Conserva el orden y los duplicados de las asociaciones recibidas.

        Args:
            records: Asociaciones con fund_isin y source_code.

        Returns:
            Copias de los registros con fund_id y source_id en lugar de esas claves.

        Raises:
            ValueError: Si un fondo o proveedor no existe.
            psycopg.Error: Si falla una consulta de referencias.
        """
        fund_isins = {record["fund_isin"] for record in records}
        source_codes = {record["source_code"] for record in records}
        fund_ids = self._funds.find_ids_by_isins(fund_isins)
        source_ids = self._data_sources.find_ids_by_codes(source_codes)

        resolved = []
        for record in records:
            prepared = dict(record)
            fund_id = fund_ids.get(prepared.pop("fund_isin"))
            if fund_id is None:
                raise ValueError("El fondo de la asociación no existe; importe funds primero.")
            source_id = source_ids.get(prepared.pop("source_code"))
            if source_id is None:
                raise ValueError("El proveedor de la asociación no existe; importe data_sources primero.")
            prepared["fund_id"] = fund_id
            prepared["source_id"] = source_id
            resolved.append(prepared)
        return resolved
