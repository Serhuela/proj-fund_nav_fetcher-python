"""Verifica code/app/application.py sin conectarse a servicios externos.

Cubre rondas inmediatas, intervalo configurado, cierre de conexiones, recuperación
tras fallos de PostgreSQL o inesperados y parada por señales.
No prueba HTTP, SQL ni Docker.
"""

import signal
from threading import Event
from unittest.mock import Mock

import psycopg
import pytest

from app import application
from utils.configuration import ConfigurationError


@pytest.fixture
def runtime(monkeypatch):
    """Prepara credenciales ficticias, reloj sin espera y dependencias simuladas.

    Args:
        monkeypatch: Aislamiento de variables y dependencias externas.

    Returns:
        Conexión simulada, recolector simulado y señal real con espera simulada.
    """
    for name in ("APP_CONFIG_FILE", "COLLECTION__INTERVAL_SECONDS", "DATABASE__NAME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("COLLECTION__INTERVAL_SECONDS", "5")
    monkeypatch.delenv("DATABASE__BOT_USER", raising=False)
    monkeypatch.setenv("BBDD_BOT_PASSWORD", "test_password")
    postgres = Mock()
    collector = Mock()
    stop = Event()
    stop.wait = Mock(side_effect=lambda interval: stop.set())
    monkeypatch.setattr(application, "Postgres", Mock(return_value=postgres))
    monkeypatch.setattr(application, "DataService", Mock())
    monkeypatch.setattr(application, "NavCollector", Mock(return_value=collector))
    monkeypatch.setattr(application, "Event", lambda: stop)
    return postgres, collector, stop


@pytest.mark.parametrize(("profile", "user"), [
    ("development", "psql_user_dev_fund_nav_bot"),
    ("production", "psql_user_pro_fund_nav_bot"),
])
def test_bot_utiliza_el_usuario_del_perfil(runtime, monkeypatch, profile, user):
    """El bot usa el rol DML del perfil y la contraseña de la terminal.

    Args:
        runtime: Dependencias simuladas.
        monkeypatch: Selección del entorno.
        profile: Perfil de configuración.
        user: Usuario DML esperado.
    """
    monkeypatch.setenv("APP_ENV", profile)
    application.run()
    assert application.Postgres.call_args.kwargs["user"] == user
    assert application.Postgres.call_args.kwargs["password"] == "test_password"


def test_recoge_al_arrancar_y_cierra_la_conexion_antes_de_esperar(runtime):
    """Recoge inmediatamente y cierra la conexión antes de la espera configurada.

    Args:
        runtime: Conexión, recolector y señal simulados.
    """
    postgres, collector, stop = runtime
    timeline = Mock()
    timeline.attach_mock(collector.collect_once, "collect")
    timeline.attach_mock(postgres.close, "close")
    timeline.attach_mock(stop.wait, "wait")

    application.run()

    assert [call[0] for call in timeline.mock_calls] == ["collect", "close", "wait"]
    stop.wait.assert_called_once_with(5)


def test_tras_un_fallo_de_base_de_datos_espera_y_abre_otra_conexion(runtime):
    """Una ronda fallida no termina el bot ni reutiliza la conexión fallida.

    Args:
        runtime: Conexión, recolector y señal simulados.
    """
    postgres, collector, stop = runtime
    application.Postgres.side_effect = [psycopg.OperationalError("Sin conexión"), postgres]

    def wait_and_stop(interval):
        """Detiene el proceso tras el segundo intento, sin esperar realmente.

        Args:
            interval: Intervalo configurado entre rondas.
        """
        if stop.wait.call_count == 2:
            stop.set()

    stop.wait.side_effect = wait_and_stop

    application.run()

    collector.collect_once.assert_called_once()
    assert [call.args[0] for call in stop.wait.call_args_list] == [5, 5]
    postgres.close.assert_called_once()


@pytest.mark.parametrize("stop_signal", [signal.SIGINT, signal.SIGTERM])
def test_la_senal_interrumpe_la_espera_y_no_inicia_otra_ronda(runtime, stop_signal):
    """Las señales de terminal y Docker detienen el proceso durante la espera.

    Args:
        runtime: Conexión, recolector y señal simulados.
        stop_signal: Señal enviada al proceso durante la espera.
    """
    postgres, collector, stop = runtime
    stop.wait.side_effect = lambda interval: signal.raise_signal(stop_signal)

    application.run()

    collector.collect_once.assert_called_once()
    postgres.close.assert_called_once()


def test_un_error_inesperado_se_registra_y_permite_la_siguiente_ronda(runtime, caplog):
    """Un fallo inesperado deja una traza y permite reintentar tras la espera.

    Args:
        runtime: Conexión, recolector y señal simulados.
        caplog: Captura de la traza que permite diagnosticar el error.
    """
    postgres, collector, stop = runtime
    error = RuntimeError("Fallo inesperado de prueba")
    next_postgres = Mock()
    application.Postgres.side_effect = [postgres, next_postgres]
    collector.collect_once.side_effect = [error, None]

    def wait_and_stop(interval):
        """Deja avanzar una ronda y detiene el proceso tras el segundo intento.

        Args:
            interval: Intervalo configurado entre rondas.
        """
        if stop.wait.call_count == 2:
            stop.set()

    stop.wait.side_effect = wait_and_stop

    application.run()

    postgres.close.assert_called_once()
    next_postgres.close.assert_called_once()
    assert collector.collect_once.call_count == 2
    assert [call.args[0] for call in stop.wait.call_args_list] == [5, 5]
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)


@pytest.mark.parametrize("interval", ["0", "-1"])
def test_rechaza_una_espera_que_provocaria_un_bucle_sin_descanso(runtime, monkeypatch, interval):
    """La configuración externa debe expresar una espera positiva.

    Args:
        runtime: Dependencias externas simuladas.
        monkeypatch: Aislamiento de la configuración de entorno.
        interval: Espera nula o negativa.
    """
    monkeypatch.setenv("COLLECTION__INTERVAL_SECONDS", interval)

    with pytest.raises(ConfigurationError):
        application.run()

    application.Postgres.assert_not_called()
