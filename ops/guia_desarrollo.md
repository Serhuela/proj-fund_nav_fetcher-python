# Trabajar en desarrollo

Recorrido para Linux o WSL con Bash. Ejecuta los comandos desde la raíz del
repositorio, salvo la descarga inicial.

- [Preparar el entorno](#preparar-el-entorno): primera vez.
- [Empezar una sesión](#empezar-una-sesión): cada vez que trabajes.
- [Cargar credenciales](#cargar-credenciales): para acceder a PostgreSQL.
- [Preparar tablas y catálogo](#preparar-tablas-y-catálogo): antes del primer arranque.
- [Ejecutar la aplicación](#ejecutar-la-aplicación) o [las pruebas](#ejecutar-las-pruebas).
- [Comprobar la recogida](README_ops.md#comprobar-la-recogida): interpretar los logs y consultar el último NAV.
- [Limpiar la base de datos](#limpiar-la-base-de-datos), [probar la imagen Docker](#probar-la-imagen-docker) y [terminar](#terminar-la-sesión).

## Preparar el entorno

Necesitas Git y `pyenv` instalados. Si todavía no tienes el repositorio:

```bash
git clone https://github.com/Serhuela/proj-fund_nav_fetcher-python.git
cd proj-fund_nav_fetcher-python
```

Crea el entorno e instala el proyecto con sus dependencias de desarrollo:

```bash
pyenv install -s 3.13.7
pyenv exec python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e . --group dev
```

La instalación editable permite modificar el código sin reinstalarlo.
`--group dev` añade las herramientas de pruebas y requiere pip 25.1 o posterior.

## Empezar una sesión

```bash
source .venv/bin/activate
export APP_ENV=development
```

Si `APP_ENV` no está definida, la aplicación ya usa `development`. La asignación
explícita asegura ese perfil en esta terminal aunque antes tuviera otro valor.

Para ejecutar solo pruebas unitarias, pasa directamente a [las pruebas](#ejecutar-las-pruebas).

## Cargar credenciales

En la misma terminal, sigue la
[guía de gestión de credenciales](dev/credentials/gestion_credenciales.md).

El bot y las pruebas de PostgreSQL usan las credenciales DML (`BBDD_BOT_*`).
Los comandos de administración necesitan también las DDL (`BBDD_DEPLOY_*`);
el script carga ambas.

## Preparar tablas y catálogo

La base `psql_ddbb_dev_fund_nav` y el esquema `nav` deben existir y ser accesibles.
Con las credenciales cargadas, crea las tablas cuando todavía no existan:

```bash
python -m app.database_cli create funds --schema nav &&
python -m app.database_cli create data_sources --schema nav &&
python -m app.database_cli create fund_sources --schema nav &&
python -m app.database_cli create fund_navs --schema nav
```

Carga después el catálogo de fondos, proveedores y asociaciones:

```bash
python -m app.database_cli load funds rsc/first_mvp/funds.csv --schema nav &&
python -m app.database_cli load data_sources rsc/first_mvp/data_sources.csv --schema nav &&
python -m app.database_cli load fund_sources rsc/first_mvp/fund_sources.csv --schema nav
```

El orden respeta las dependencias. Si falla un comando, la cadena se detiene;
las operaciones anteriores quedan guardadas. Repetir la carga no actualiza
ni duplica los registros existentes.

## Ejecutar la aplicación

Con tablas, catálogo y credenciales preparados:

```bash
python -m app.main
```

El bot consulta periódicamente los fondos activos y guarda sus valoraciones
en PostgreSQL. La primera ronda empieza al arrancar. Con el catálogo del MVP
deberías ver un fondo (`ES0152769032`) y, si la tabla está vacía y la consulta
tiene éxito, un mensaje `Guardado`. El bot espera cinco segundos después de
cada ronda. Detén el proceso con Ctrl+C y
[comprueba la recogida](README_ops.md#comprobar-la-recogida).

## Ejecutar las pruebas

Pruebas unitarias, sin acceso a PostgreSQL ni a proveedores web:

```bash
pytest
```

Para las pruebas de integración necesitas acceso a Quefondos y a PostgreSQL de
desarrollo, con las credenciales DML cargadas y permiso `TEMPORARY` en esa
base. Las pruebas crean tablas temporales en su propia conexión; no necesitas
preparar las tablas permanentes ni cargar el catálogo.

Solo integración:

```bash
pytest -m integration
```

Pruebas unitarias y de integración:

```bash
pytest -m ''
```

`-m ''` elimina el filtro que excluye la integración por defecto. La integración
con PostgreSQL exige el perfil `development`, seleccionado al empezar la sesión.

Cada ejecución muestra la cobertura en la terminal y genera un informe
detallado. Abre `htmlcov/index.html` en el navegador para consultarlo.
La organización de los tests se describe en [tests/](../tests/README_tests.md).

## Limpiar la base de datos

Con ambas credenciales cargadas, ejecuta solo la operación que necesites.
Cada comando pide confirmar `psql_ddbb_dev_fund_nav.nav`.

Vaciar únicamente las valoraciones:

```bash
python -m app.database_cli truncate fund_navs --schema nav
```

Vaciar todas las tablas y reiniciar sus IDs:

```bash
python -m app.database_cli truncate fund_navs fund_sources funds data_sources --schema nav
```

Eliminar las tablas y vistas ordinarias, conservando el esquema:

```bash
python -m app.database_cli clear --schema nav
```

## Probar la imagen Docker

Con Docker instalado, construye la imagen local:

```bash
docker build -f ops/docker/Dockerfile -t fund-nav-fetcher:local .
```

Ejecuta contra desarrollo, con tablas, catálogo y credenciales DML preparados:

```bash
docker run --rm --init --stop-timeout 60 \
  -e APP_ENV=development \
  -e BBDD_BOT_USERNAME -e BBDD_BOT_PASSWORD fund-nav-fetcher:local
```

Aquí `APP_ENV=development` es necesario: la imagen selecciona producción por
defecto. Ctrl+C detiene el contenedor.

## Terminar la sesión

Si cargaste credenciales, sigue los pasos para
[retirarlas y bloquear Bitwarden](dev/credentials/gestion_credenciales.md#al-terminar).

Sal del entorno virtual:

```bash
deactivate
unset APP_ENV
```
