"""Comprobaciones de solo lectura para conexiones administrativas de PostgreSQL."""

from collections.abc import Iterable

from database.postgres import Postgres


def verify_access(db: Postgres, database: str, user: str, schema: str, *, ddl: bool) -> None:
    """Verifica el destino y los permisos de una conexión recién abierta.

    Args:
        db: Conexión sin operaciones pendientes. Se cierra la transacción de lectura.
        database: Base esperada.
        user: Rol esperado.
        schema: Esquema que debe permitir USAGE.
        ddl: Solo el rol DDL debe disponer de CREATE.

    Raises:
        ValueError: Si el destino, el usuario o los permisos no coinciden.
        psycopg.Error: Si falla la consulta o el cierre de la transacción.
    """
    try:
        status = db.execute(
            "SELECT current_database() AS database_name, current_user AS role_name, "
            "has_schema_privilege(%s, 'USAGE') AS can_use, "
            "has_schema_privilege(%s, 'CREATE') AS can_create",
            (schema, schema),
        )
    finally:
        db.rollback()
    if not status or status["database_name"] != database or status["role_name"] != user:
        raise ValueError("La base o el rol de la conexión no coincide con el destino.")
    if not status["can_use"] or status["can_create"] != ddl:
        raise ValueError(f"Permisos de esquema inesperados para {user}. Revisa USAGE y CREATE.")


def verify_table_access(db: Postgres, schema: str, tables: Iterable[str]) -> None:
    """Exige lectura e inserción en todas las tablas antes de cargar el catálogo.

    Args:
        db: Conexión DML sin escrituras pendientes.
        schema: Esquema de las tablas.
        tables: Nombres de las tablas necesarias para el bot.

    Raises:
        ValueError: Si falta alguna tabla o permiso.
        psycopg.Error: Si falla la consulta o el cierre de la transacción.
    """
    try:
        allowed = db.fetch_all(
            "SELECT c.relname FROM pg_catalog.pg_class c "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = %s AND c.relkind IN ('r', 'p') "
            "AND has_table_privilege(c.oid, 'SELECT') AND has_table_privilege(c.oid, 'INSERT')",
            (schema,),
        )
    finally:
        db.rollback()
    missing = sorted(set(tables) - {row["relname"] for row in allowed})
    if missing:
        raise ValueError(f"El bot necesita SELECT e INSERT en: {', '.join(missing)}.")
