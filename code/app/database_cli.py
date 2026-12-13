"""Inicialización de bases de datos y administración de desarrollo."""

import argparse
import csv
import os
import warnings
from contextlib import ExitStack
from getpass import GetPassWarning, getpass
from pathlib import Path

import psycopg

from app.catalog_csv import read_csv, read_initial_catalog
from database.access import verify_access, verify_table_access
from database.postgres import Postgres
from services.data_service import DataService
from services.schema_admin_service import SchemaAdminService
from utils.configuration import DEFAULT_CONFIG, Configuration, Environment
from utils.custom_logging import get_logger


logger = get_logger(__name__)

CATALOG_DIR = Path(__file__).resolve().parents[2] / "rsc" / "first_mvp"
TABLES = ("funds", "data_sources", "fund_sources", "fund_navs")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Define los comandos y lee sus argumentos de la línea de comandos.

    Args:
        argv: Argumentos que se quieren interpretar. Si es None, usa los
            recibidos al ejecutar el programa.

    Returns:
        Operación solicitada y argumentos correspondientes al comando.

    Raises:
        SystemExit: Si se solicita la ayuda o los argumentos no son válidos.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.set_defaults(environment=None, schema=None)
    subparsers = parser.add_subparsers(dest="operation", required=True)
    development = subparsers.add_parser("init-development", help="Inicializar desarrollo.")
    development.set_defaults(environment=Environment.DEVELOPMENT)
    production = subparsers.add_parser("init-production", help="Inicializar producción.")
    production.set_defaults(environment=Environment.PRODUCTION)

    create = subparsers.add_parser("create", help="Crear una tabla desde data_model/.")
    create.add_argument("table", choices=TABLES)
    create.add_argument("--schema")

    load = subparsers.add_parser("load", help="Importar filas CSV de forma aditiva.")
    load.add_argument("table", choices=TABLES)
    load.add_argument("csv_file", type=Path)
    load.add_argument("--schema")

    truncate = subparsers.add_parser("truncate", help="Vaciar tablas y reiniciar sus IDs.")
    truncate.add_argument("tables", nargs="+", choices=TABLES)
    truncate.add_argument("--schema")

    clear = subparsers.add_parser("clear", help="Eliminar tablas y vistas ordinarias del esquema.")
    clear.add_argument("--schema")

    return parser.parse_args(argv)


def _destination(config: Configuration, args: argparse.Namespace) -> str:
    """Valida el destino antes de pedir contraseñas o abrir conexiones.

    Args:
        config: Configuración efectiva del comando.
        args: Perfil explícito de inicialización o esquema de desarrollo.

    Returns:
        Esquema autorizado para esta operación.

    Raises:
        ValueError: Si el perfil, la base, el esquema o el modo SSL no son válidos.
    """
    database = config.get("database.name", required=True)
    # El destino autorizado procede del YAML del proyecto, no de la terminal.
    reference = Configuration(DEFAULT_CONFIG, environment=config.environment)
    expected = reference.get("database.name", use_env=False, required=True)
    if args.environment is not None:
        initial_schema = reference.get("database.schema", use_env=False, required=True)
        if (
            database != expected
            or config.get("database.schema") != initial_schema
            or config.get("database.sslmode") not in ("require", "verify-ca", "verify-full")
        ):
            raise ValueError(f"{args.operation} requiere {expected}.{initial_schema} y conexión SSL.")
        return initial_schema

    if config.environment != Environment.DEVELOPMENT or database != expected:
        raise ValueError("Operación restringida a la base de desarrollo de config.yaml.")
    schema = args.schema if args.schema is not None else config.get("database.schema", required=True)
    if not schema or schema in ("public", "information_schema") or schema.startswith("pg_"):
        raise ValueError("No se admite un esquema vacío, public ni esquemas de sistema.")
    return schema


def _credentials(config: Configuration, *, ddl: bool) -> tuple[str, str]:
    """Lee el usuario del perfil y obtiene la contraseña del rol correspondiente.

    Args:
        config: Perfil validado para la operación.
        ddl: True para administrar tablas, False para operar con datos.

    Returns:
        Usuario y contraseña para la conexión.

    Raises:
        ValueError: Si falta el usuario o la contraseña.
        GetPassWarning: Si la terminal no permite ocultar la contraseña.
        EOFError: Si se interrumpe la entrada.
    """
    key = "database.deploy_user" if ddl else "database.bot_user"
    user = config.get(key, required=True)
    if config.environment == Environment.PRODUCTION:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass(f"Contraseña de {user}: ")
        if not password:
            raise ValueError("La contraseña no puede estar vacía.")
    else:
        variable = "BBDD_DEPLOY_PASSWORD" if ddl else "BBDD_BOT_PASSWORD"
        password = os.environ.get(variable)
        if not password:
            raise ValueError(f"Falta la contraseña de desarrollo: {variable}.")
    return user, password


def _connect(config: Configuration, stack: ExitStack, *, ddl: bool, initialize: bool) -> Postgres:
    """Abre la conexión del rol solicitado y programa su cierre al terminar el comando.

    Args:
        config: Configuración del destino autorizado.
        stack: Gestiona el cierre incluso si falla la comprobación de permisos.
        ddl: True para el administrador y False para el bot.
        initialize: Comprueba los permisos del esquema antes de inicializar.

    Returns:
        Conexión registrada para la duración del comando.

    Raises:
        ValueError: Si faltan credenciales o no coinciden el destino o los permisos.
        GetPassWarning: Si la terminal no permite ocultar la contraseña.
        EOFError: Si se interrumpe la entrada.
        psycopg.Error: Si falla la conexión o su validación.
    """
    user, password = _credentials(config, ddl=ddl)
    database = config.get("database.name", required=True)
    options = "-c lock_timeout=5000"
    if initialize:
        options = f"{options} -c statement_timeout=30000"
    db = Postgres(
        host=config.get("database.host", required=True),
        port=config.get("database.port", cast=int, required=True),
        dbname=database,
        user=user,
        password=password,
        sslmode=config.get("database.sslmode", required=True),
        connect_timeout=config.get("database.connect_timeout", cast=int, required=True),
        options=options,
    )
    stack.callback(db.close)
    if initialize:
        verify_access(db, database, user, config.get("database.schema", required=True), ddl=ddl)
    return db


def _confirm(target: str, action: str) -> bool:
    """Exige escribir el destino antes de inicializar, vaciar o eliminar tablas.

    Args:
        target: Base y esquema de destino.
        action: Descripción de la operación.

    Returns:
        True si la confirmación coincide exactamente con el destino.

    Raises:
        EOFError: Si se cierra la entrada antes de confirmar.
    """
    logger.info(f"{action} Destino: {target}.")
    if input(f"Escribe {target} para confirmar: ") != target:
        logger.info("Operación cancelada.")
        return False
    return True


def _run(args: argparse.Namespace) -> None:
    """Prepara los datos de entrada y ejecuta el comando con conexiones dedicadas.

    Args:
        args: Argumentos validados por el analizador de la CLI.

    Raises:
        ValueError: Si los datos, el destino o los permisos no son válidos.
        OSError: Si no se puede leer un archivo.
        csv.Error: Si falla la lectura del catálogo.
        EOFError: Si se interrumpe la entrada.
        GetPassWarning: Si no se puede ocultar la contraseña.
        psycopg.Error: Si falla una operación de base de datos.
    """
    config = Configuration(environment=args.environment)
    schema = _destination(config, args)
    target = f"{config.get('database.name')}.{schema}"
    catalog = None
    if args.environment is not None:
        catalog = read_initial_catalog(CATALOG_DIR)
        host = config.get("database.host", required=True)
        port = config.get("database.port", cast=int, required=True)
        logger.info(f"Servidor: {host}:{port}")
        logger.info(
            f"Fondos: {len(catalog.funds)}. Proveedores: {len(catalog.sources)}. "
            f"Asociaciones: {len(catalog.routes)}."
        )
        if not _confirm(target, "Inicializar tablas y catálogo."):
            return
    elif args.operation == "truncate":
        if not _confirm(target, f"Se vaciarán estas tablas: {', '.join(args.tables)}"):
            return
    elif args.operation == "clear":
        if not _confirm(target, "Se eliminarán las tablas y vistas. Se conservará el esquema."):
            return

    with ExitStack() as stack:
        deploy = _connect(config, stack, ddl=True, initialize=catalog is not None)
        bot = _connect(config, stack, ddl=False, initialize=catalog is not None)
        admin = SchemaAdminService(deploy, schema=schema)
        data = DataService(bot, schema=schema)
        if catalog is not None:
            if not admin.initialize_tables():
                logger.info("Las cuatro tablas ya existen.")
            verify_table_access(bot, schema, TABLES)
            results = data.initialize_catalog(catalog)
            for table, result in results.items():
                logger.info(f"{table}: {result.inserted} altas, {result.skipped} omisiones.")
            logger.info(f"Catálogo verificado: {len(catalog.routes)} asociaciones activas.")
        elif args.operation == "load":
            columns, rows = read_csv(args.csv_file)
            data.import_catalog(args.table, columns, rows)
        elif args.operation == "create":
            admin.create_table(args.table)
        elif args.operation == "truncate":
            admin.truncate_tables(args.tables)
        elif args.operation == "clear":
            admin.clear_tables_and_views()


def main(argv: list[str] | None = None) -> None:
    """Ejecuta la CLI sin exponer los mensajes del controlador de base de datos.

    Args:
        argv: Argumentos del comando o None para leer la línea de comandos.

    Raises:
        SystemExit: Si se solicita ayuda, falla la operación o se interrumpe la entrada.
    """
    try:
        _run(parse_args(argv))
    except (GetPassWarning, EOFError, KeyboardInterrupt):
        logger.warning("Operación interrumpida. Usa una terminal interactiva.")
        raise SystemExit(1) from None
    except psycopg.Error as error:
        logger.error(f"Error de PostgreSQL: {type(error).__name__}.")
        raise SystemExit(1) from None
    except (ValueError, OSError, csv.Error) as error:
        logger.error(f"Operación fallida: {error}")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
