# proj-fund_nav_fetcher-python

Obtención y almacenamiento de valores liquidativos (NAV) de fondos de inversión para su consulta posterior.

## Estructura del repositorio

Las carpetas principales y su contenido son:

```text
.
├── .github/workflows/     # Automatización con GitHub Actions.
├── code/                 # Código Python de la aplicación.
│   ├── app/              # Arranque del bot y comandos de administración.
│   ├── nav_crawlers/     # Consulta de valores liquidativos por proveedor.
│   ├── services/         # Operaciones de alto nivel para la aplicación.
│   ├── repositories/     # Acceso a las tablas de PostgreSQL.
│   ├── database/         # Conexión y ejecución de SQL.
│   ├── models/           # Objetos de datos de consulta y persistencia.
│   └── utils/            # Utilidades compartidas.
├── tests/                # Pruebas del proyecto, organizadas por tipo.
│   ├── unitarios/        # Pruebas con dependencias externas simuladas.
│   └── integracion/      # Pruebas contra servicios externos.
├── ops/                  # Entornos, credenciales, instalación y despliegue.
├── design/               # Diagramas de arquitectura y clases.
├── data_model/           # Definiciones SQL y diagramas del modelo de datos.
├── documentation/        # Documentación técnica del proyecto.
│   └── LaTeX/            # Memoria técnica: fuentes LaTeX y PDF.
├── docs/                 # Página pública del proyecto.
└── rsc/                  # Recursos de apoyo para investigar y documentar.
```

## Por dónde empezar

Antes de modificar el repositorio, consulta [AGENTS.md](AGENTS.md) y el README
de la carpeta en la que vayas a trabajar.

- Para preparar el entorno y trabajar con el código, consulta [ops/dev/](ops/dev/README_dev.md).
- Para ejecutar el bot, consulta los [comandos de la aplicación](code/app/README_app.md); para consultar un proveedor desde Python, utiliza los [recolectores](code/nav_crawlers/README_nav_crawlers.md).
- Para orientarte en la implementación y sus pruebas, consulta [code/](code/README_code.md) y [tests/](tests/README_tests.md).
- Para instalar o desplegar la aplicación en producción, consulta [ops/](ops/README_ops.md).
- Para conocer el diseño y las decisiones técnicas, consulta la [memoria técnica](documentation/LaTeX/main.pdf); sus fuentes e instrucciones de compilación están en [LaTeX/](documentation/LaTeX/README_LaTeX.md).
- Para ver la presentación pública del proyecto, consulta [docs/](docs/index.html); para editarla, sigue su [guía de trabajo](docs/README_docs.md).

El recolector periódico consulta los fondos activos del catálogo, elige la
valoración más reciente entre sus proveedores y la guarda sin duplicar fondo y
fecha. Espera cinco segundos entre rondas en desarrollo y seis horas en
producción. Su ejecución con credenciales DML se explica en los
[comandos de la aplicación](code/app/README_app.md) y en la
[guía de Docker](ops/docker/README_docker.md).

## Licencia

Consulta [LICENSE](LICENSE).
