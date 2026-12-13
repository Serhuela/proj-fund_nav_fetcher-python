"""Verifica los comandos y las protecciones de code/app/database_cli.py.

Comprueba la confirmación del destino y el rechazo de conexiones no permitidas.
Comprueba la inicialización de ambos entornos con conexiones simuladas.
No ejecuta SQL ni utiliza credenciales reales.
"""

from unittest.mock import Mock

import pytest

from app import database_cli
from utils.configuration import Environment


# --- Confirmar el destino: exigir el nombre completo antes de autorizar borrados. ---


@pytest.mark.parametrize(("answer", "expected"), [
    pytest.param("psql_ddbb_dev_fund_nav.nav", True, id="destino-exacto"),
    pytest.param("psql_ddbb_dev_fund_nav.other", False, id="destino-distinto"),
])
def test_confirmation_requires_exact_target(monkeypatch, answer, expected):
    """Solo autoriza la operación cuando se escribe el destino completo correcto.

    Args:
        monkeypatch: Sustituye la respuesta por teclado.
        answer: Destino que escribe el usuario.
        expected: Indica si la respuesta debe autorizar la operación.
    """
    monkeypatch.setattr("builtins.input", Mock(return_value=answer))

    assert database_cli._confirm("psql_ddbb_dev_fund_nav.nav", "Eliminar tablas.") is expected


# --- Proteger la conexión: rechazar destinos fuera del desarrollo permitido. ---


@pytest.mark.parametrize(("environment", "database_name", "schema"), [
    pytest.param(
        Environment.PRODUCTION, "psql_ddbb_dev_fund_nav", "nav", id="produccion",
    ),
    pytest.param(
        Environment.DEVELOPMENT, "other_database", "nav", id="otra-base",
    ),
    pytest.param(
        Environment.DEVELOPMENT, "psql_ddbb_dev_fund_nav", "public", id="esquema-protegido",
    ),
])
def test_connection_rejects_forbidden_destination(monkeypatch, environment, database_name, schema, caplog):
    """Rechaza destinos prohibidos antes de abrir una conexión PostgreSQL.

    Args:
        monkeypatch: Sustituye la configuración y la apertura de conexiones.
        environment: Entorno solicitado por la configuración.
        database_name: Nombre de la base de datos configurada.
        schema: Esquema de destino solicitado.
        caplog: Registro de errores de la CLI.
    """
    monkeypatch.setenv("APP_ENV", environment.value)
    monkeypatch.setenv("DATABASE__NAME", database_name)
    monkeypatch.delenv("APP_CONFIG_FILE", raising=False)
    connect = Mock()
    monkeypatch.setattr(database_cli, "Postgres", connect)

    with pytest.raises(SystemExit) as failure:
        database_cli.main(["clear", "--schema", schema])

    assert failure.value.code == 1
    assert "restringida" in caplog.text or "esquema" in caplog.text
    connect.assert_not_called()


@pytest.fixture
def production(monkeypatch):
    """Simula el destino y las dos conexiones sin acceder a producción.

    Args:
        monkeypatch: Sustituciones de terminal, entorno y base de datos.

    Returns:
        Constructor de conexiones y conexiones DDL y DML simuladas.
    """
    for key in (
        "APP_CONFIG_FILE", "DATABASE__NAME", "DATABASE__SCHEMA", "DATABASE__SSLMODE",
        "DATABASE__DEPLOY_USER", "DATABASE__BOT_USER",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr("builtins.input", lambda _: "psql_ddbb_pro_fund_nav.nav")
    monkeypatch.setattr(database_cli, "getpass", Mock(side_effect=["ddl-test", "dml-test"]))
    deploy, bot = Mock(), Mock()
    for db, role in ((deploy, "psql_user_pro_fund_nav_deploy"), (bot, "psql_user_pro_fund_nav_bot")):
        db.execute.return_value = {
            "database_name": "psql_ddbb_pro_fund_nav",
            "role_name": role,
            "can_use": True,
            "can_create": db is deploy,
        }
    bot.fetch_all.return_value = [{"relname": table} for table in database_cli.TABLES]
    connect = Mock(side_effect=[deploy, bot])
    monkeypatch.setattr(database_cli, "Postgres", connect)
    return connect, deploy, bot


def test_cancelar_produccion_no_abre_conexiones(production, monkeypatch):
    """Una confirmación incorrecta cancela antes de pedir secretos.

    Args:
        production: Conexiones simuladas.
        monkeypatch: Sustitución de la confirmación.
    """
    connect, _, _ = production
    monkeypatch.setattr("builtins.input", lambda _: "sí")
    database_cli.main(["init-production"])
    connect.assert_not_called()
    database_cli.getpass.assert_not_called()


@pytest.mark.parametrize(("variable", "value"), [
    ("DATABASE__NAME", "psql_ddbb_dev_fund_nav"),
    ("DATABASE__SCHEMA", "otro"),
])
def test_destino_incorrecto_no_solicita_claves(production, monkeypatch, variable, value, caplog):
    """Una sobrescritura de desarrollo no puede redirigir la inicialización.

    Args:
        production: Conexiones simuladas.
        monkeypatch: Sobrescritura del destino.
        variable: Parámetro de conexión que se modifica.
        value: Valor no autorizado.
        caplog: Registro de errores de la CLI.
    """
    monkeypatch.setenv(variable, value)
    with pytest.raises(SystemExit):
        database_cli.main(["init-production"])
    assert "init-production requiere" in caplog.text
    database_cli.getpass.assert_not_called()


def test_yaml_externo_no_autoriza_otra_base(production, monkeypatch, tmp_path, caplog):
    """Un archivo alternativo no puede autorizar el borrado en producción.

    Args:
        production: Conexiones simuladas.
        monkeypatch: Selección del archivo externo.
        tmp_path: Carpeta temporal para el YAML de prueba.
        caplog: Registro de errores de la CLI.
    """
    path = tmp_path / "otra.yaml"
    path.write_text("development:\n  database:\n    name: psql_ddbb_pro_fund_nav\n", encoding="utf-8")
    monkeypatch.setenv("APP_CONFIG_FILE", str(path))
    with pytest.raises(SystemExit):
        database_cli.main(["clear", "--schema", "nav"])
    assert "restringida" in caplog.text
    connect, _, _ = production
    connect.assert_not_called()


def test_rol_incorrecto_impide_crear_tablas(production, caplog):
    """Se validan ambas conexiones antes del DDL y se cierran ante errores.

    Args:
        production: Conexiones simuladas.
        caplog: Registro de errores de la CLI.
    """
    _, deploy, bot = production
    bot.execute.return_value["role_name"] = deploy.execute.return_value["role_name"]
    with pytest.raises(SystemExit):
        database_cli.main(["init-production"])
    assert "rol de la conexión" in caplog.text
    deploy.execute_script.assert_not_called()
    deploy.close.assert_called_once()
    bot.close.assert_called_once()


@pytest.mark.parametrize("environment", ["development", "production"])
def test_inicializacion_separa_roles_y_oculta_claves(production, monkeypatch, caplog, environment):
    """La CLI usa los dos roles previstos y solo informa de los recuentos.

    Args:
        production: Conexiones simuladas.
        monkeypatch: Sustitución de los servicios.
        caplog: Mensajes emitidos por la CLI.
        environment: Perfil solicitado por el comando.
    """
    connect, deploy, bot = production
    monkeypatch.setenv("BBDD_DEPLOY_PASSWORD", "dev-ddl")
    monkeypatch.setenv("BBDD_BOT_PASSWORD", "dev-dml")
    if environment == "development":
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setattr("builtins.input", lambda _: "psql_ddbb_dev_fund_nav.nav")
        for db, user in ((deploy, "psql_user_dev_fund_nav_deploy"), (bot, "psql_user_dev_fund_nav_bot")):
            db.execute.return_value.update(database_name="psql_ddbb_dev_fund_nav", role_name=user)
        expected = ["dev-ddl", "dev-dml"]
    else:
        expected = ["ddl-test", "dml-test"]
    admin, data = Mock(), Mock()
    monkeypatch.setattr(database_cli, "SchemaAdminService", admin)
    monkeypatch.setattr(database_cli, "DataService", data)
    data.return_value.initialize_catalog.return_value = {"funds": Mock(inserted=1, skipped=0)}
    database_cli.main([f"init-{environment}"])
    assert [call.kwargs["user"] for call in connect.call_args_list] == [
        deploy.execute.return_value["role_name"], bot.execute.return_value["role_name"]
    ]
    assert [call.kwargs["password"] for call in connect.call_args_list] == expected
    if environment == "development":
        database_cli.getpass.assert_not_called()
        assert all(
            call.kwargs["dbname"] == "psql_ddbb_dev_fund_nav"
            for call in connect.call_args_list
        )
    admin.assert_called_once_with(deploy, schema="nav")
    data.assert_called_once_with(bot, schema="nav")
    output = caplog.text
    assert "funds: 1 altas" in output
    assert all(password not in output for password in expected)


def test_desarrollo_sin_credenciales_no_pide_claves(production, monkeypatch, caplog):
    """La falta de credenciales de desarrollo no activa el flujo de producción.

    Args:
        production: Conexiones simuladas.
        monkeypatch: Simulación de la confirmación y del entorno incompleto.
        caplog: Registro de errores de la CLI.
    """
    connect, _, _ = production
    monkeypatch.setattr("builtins.input", lambda _: "psql_ddbb_dev_fund_nav.nav")
    monkeypatch.delenv("BBDD_DEPLOY_PASSWORD", raising=False)
    with pytest.raises(SystemExit):
        database_cli.main(["init-development"])
    assert "BBDD_DEPLOY_PASSWORD" in caplog.text
    database_cli.getpass.assert_not_called()
    connect.assert_not_called()


@pytest.mark.parametrize("command", [
    ["create", "funds"], ["load", "funds", "funds.csv"], ["truncate", "funds"], ["clear"],
])
def test_produccion_rechaza_operaciones_individuales(production, monkeypatch, command, caplog):
    """Un perfil de producción no habilita los comandos de desarrollo.

    Args:
        production: Conexiones simuladas.
        monkeypatch: Selección del perfil.
        command: Operación de desarrollo.
        caplog: Registro de errores de la CLI.
    """
    connect, _, _ = production
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(SystemExit):
        database_cli.main(command)
    assert "restringida" in caplog.text
    connect.assert_not_called()


def test_permisos_insuficientes_impiden_la_carga(production, monkeypatch, caplog):
    """No importa datos si el bot no tiene acceso a todas las tablas.

    Args:
        production: Conexiones simuladas.
        monkeypatch: Sustitución del servicio de datos.
        caplog: Registro de errores de la CLI.
    """
    _, _, bot = production
    bot.fetch_all.return_value = [{"relname": "funds"}]
    monkeypatch.setattr(database_cli, "SchemaAdminService", Mock())
    data = Mock()
    monkeypatch.setattr(database_cli, "DataService", data)
    with pytest.raises(SystemExit):
        database_cli.main(["init-production"])
    assert "fund_navs" in caplog.text
    data.return_value.initialize_catalog.assert_not_called()


def test_catalogo_incoherente_se_rechaza_antes_de_crear_tablas(production, monkeypatch, tmp_path, caplog):
    """Una ruta sin proveedor impide la conexión incluso en un esquema vacío.

    Args:
        production: Conexiones simuladas.
        monkeypatch: Selección de la carpeta de prueba.
        tmp_path: Directorio de los archivos de prueba.
        caplog: Registro de errores de la CLI.
    """
    connect, _, _ = production
    for path in database_cli.CATALOG_DIR.glob("*.csv"):
        contents = path.read_text(encoding="utf-8")
        if path.name == "fund_sources.csv":
            contents = contents.replace(",quefondos,", ",desconocido,")
        (tmp_path / path.name).write_text(contents, encoding="utf-8")
    monkeypatch.setattr(database_cli, "CATALOG_DIR", tmp_path)
    with pytest.raises(SystemExit):
        database_cli.main(["init-production"])
    assert "asociaciones" in caplog.text
    database_cli.getpass.assert_not_called()
    connect.assert_not_called()
