"""Carga parámetros YAML y variables de entorno sin registrar sus valores.

La prioridad es: variables de entorno > perfil activo > perfil default.
Sin perfil explícito, APP_ENV selecciona el entorno y por defecto se usa development.
"""

import os
from enum import Enum
from pathlib import Path
from typing import Any, Callable

import yaml


DEFAULT_CONFIG = Path(__file__).with_name("config.yaml")


class Environment(str, Enum):
    """Entornos de ejecución admitidos por la aplicación."""

    DEVELOPMENT = "development"
    PRODUCTION = "production"


class ConfigurationError(ValueError):
    """Indica un YAML inválido, un perfil inválido o un parámetro incorrecto."""


class Configuration:
    """Proporciona acceso a parámetros anidados de YAML y del entorno.

    Args:
        path: Ruta del YAML. Si se omite, usa APP_CONFIG_FILE o el config.yaml
            incluido junto a este módulo. Las rutas relativas parten del
            directorio de trabajo del proceso.
        environment: Perfil explícito con prioridad sobre APP_ENV.

    Raises:
        OSError: Si no puede leerse el archivo solicitado.
        ConfigurationError: Si la raíz del YAML no es un mapa o el perfil
            seleccionado no está admitido.
    """

    def __init__(
        self, path: str | Path | None = None, *, environment: Environment | None = None
    ) -> None:
        """Lee el YAML y combina default con el perfil seleccionado.

        Args:
            path: Ruta explícita; si es None, usa APP_CONFIG_FILE o el YAML
                incluido junto al módulo. Las rutas relativas parten del cwd.
            environment: Perfil explícito. Si se omite, se utiliza APP_ENV.

        Raises:
            OSError: Si no puede leerse el fichero.
            UnicodeError: Si su contenido no puede decodificarse como UTF-8.
            ConfigurationError: Si el YAML o el entorno no son válidos.
        """
        selected_path = path if path is not None else os.environ.get("APP_CONFIG_FILE", DEFAULT_CONFIG)
        self._source_path = Path(selected_path).resolve()
        try:
            with self._source_path.open(encoding="utf-8") as stream:
                data = yaml.safe_load(stream)
        except yaml.YAMLError:
            # No exponer fragmentos del YAML.
            raise ConfigurationError("El fichero de configuración no es YAML válido.") from None
        if data is None:
            data = {}
        if not isinstance(data, dict):
            raise ConfigurationError("La raíz del YAML debe ser un mapa de parámetros.")

        environment_value = environment or os.environ.get("APP_ENV", Environment.DEVELOPMENT.value)
        try:
            self._environment = Environment(environment_value)
        except ValueError:
            raise ConfigurationError(
                "APP_ENV debe ser development o production."
            ) from None

        self._data = self._merge(
            data.get("default", {}),
            data.get(self._environment.value, {}),
        )

    @classmethod
    def _merge(cls, base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
        """Combina mapas de parámetros dando prioridad al perfil activo.

        Args:
            base: Valores comunes o combinación previa de parámetros.
            overrides: Valores que sustituyen a base, combinando los mapas anidados.

        Returns:
            Mapa combinado sin modificar los argumentos; los valores que no se
            combinan se conservan sin realizar una copia profunda.
        """
        result = dict(base)
        for key, value in overrides.items():
            if isinstance(result.get(key), dict) and isinstance(value, dict):
                result[key] = cls._merge(result[key], value)
            else:
                result[key] = value
        return result

    @property
    def source_path(self) -> Path:
        """Devuelve la ruta absoluta del fichero YAML cargado."""
        return self._source_path

    @property
    def environment(self) -> Environment:
        """Devuelve el perfil explícito o, en su defecto, el de APP_ENV o desarrollo."""
        return self._environment

    def get(
        self,
        key: str,
        default: Any = None,
        *,
        env_var: str | None = None,
        use_env: bool = True,
        cast: Callable[[Any], Any] | None = None,
        required: bool = False,
    ) -> Any:
        """Obtiene un parámetro aplicando entorno > perfil > default.

        Args:
            key: Ruta separada por puntos, por ejemplo database.schema.
            default: Valor usado si la ruta no existe en el YAML ni en el entorno.
            env_var: Nombre de entorno alternativo. Por defecto se transforma
                database.schema en DATABASE__SCHEMA.
            use_env: Si es False, lee el valor del YAML sin sobrescrituras.
            cast: Conversión opcional, por ejemplo int o float. Para booleanos
                acepta bool con true/false, yes/no, on/off o 1/0.
            required: Rechaza valores ausentes, nulos o cadenas vacías.

        Returns:
            El valor seleccionado, convertido si se solicita. Sin cast, el
            entorno devuelve cadenas y el YAML conserva sus tipos originales.

        Raises:
            ConfigurationError: Si falta un valor obligatorio o falla la
                conversión por ValueError o TypeError. No incluye su valor.
        """
        variable = env_var if env_var is not None else key.upper().replace(".", "__")
        if use_env and variable in os.environ:
            value = os.environ[variable]
        else:
            value = self._data
            for part in key.split("."):
                if not isinstance(value, dict) or part not in value:
                    value = default
                    break
                value = value[part]
        if required and (value is None or value == ""):
            raise ConfigurationError(f"Falta el parámetro obligatorio: {key}.")
        if cast is None or value is None:
            return value
        try:
            if cast is bool:
                normalized = str(value).strip().lower()
                if normalized in {"true", "yes", "on", "1"}:
                    return True
                if normalized in {"false", "no", "off", "0"}:
                    return False
                raise ValueError
            return cast(value)
        except (ValueError, TypeError):
            raise ConfigurationError(f"Tipo inválido para el parámetro: {key}.") from None
