# Pruebas

Pruebas automatizadas para verificar el comportamiento de la aplicación.

## Organización

- `unitarios/`: pruebas con dependencias aisladas.
- `integracion/`: pruebas de colaboración con sistemas externos.

Ambas replican la estructura de `code/`. Los ficheros añaden `_test` al nombre
del módulo probado; los datos de prueba se guardan en `fixtures/` junto a sus tests.

## Ejecución

Consulta los comandos y requisitos en la
[guía de desarrollo](../ops/guia_desarrollo.md#ejecutar-las-pruebas).
