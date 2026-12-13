# Puntos de entrada

Esta carpeta reúne los puntos de entrada para ejecutar el recolector de
valores liquidativos y administrar la base de datos.

- [`app.main`](main.py): arranca el bot en [desarrollo](../../ops/guia_desarrollo.md#ejecutar-la-aplicación) con `python -m app.main`.
- [`app.entrypoint`](entrypoint.py): arranca el mismo bot desde el contenedor Docker.
- [`app.database_cli`](database_cli.py): inicializa las bases de datos y permite administrar la de desarrollo.

## Uso de `app.database_cli`

Desde la raíz del repositorio, con el entorno virtual activado, ejecuta
`python -m app.database_cli <comando>`. Para consultar las opciones:

```bash
python -m app.database_cli --help
python -m app.database_cli load --help
```

Para crear las tablas y cargar el catálogo inicial, elige el comando según
el destino. Ambos piden confirmación y seleccionan el perfil sin depender de `APP_ENV`.

- [Desarrollo](../../ops/guia_desarrollo.md#preparar-tablas-y-catálogo): `python -m app.database_cli init-development`. Usa las contraseñas cargadas desde Bitwarden.
- [Producción](../../ops/guia_produccion.md#inicializar-la-base-de-datos): `python -m app.database_cli init-production`. Solicita ambas contraseñas por terminal.

**Solo en desarrollo** (`APP_ENV=development`):

- `create <tabla>`: crea una tabla.
- `load <tabla> <archivo.csv>`: añade registros sin sobrescribir los existentes.
- `truncate <tabla> [<tabla> ...]`: vacía las tablas indicadas y reinicia sus identificadores.
- `clear`: elimina las tablas y vistas ordinarias del esquema, pero conserva el esquema.

Estos cuatro comandos admiten `--schema`. Por ejemplo, para importar fondos:

```bash
python -m app.database_cli load funds rsc/first_mvp/funds.csv --schema nav
```
