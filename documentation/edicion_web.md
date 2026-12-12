# Editar y revisar la página pública

Edita `docs/index.html` y ejecuta desde la raíz del repositorio:

```bash
python -m http.server --directory docs 8000
```

Abre `http://localhost:8000` en el navegador.

## Diagrama de arquitectura

`docs/assets/arquitectura.svg` es una copia de la exportación de
`design/arquitectura.drawio`. Modifica esa fuente y exporta con Draw.io siguiendo
la [guía de exportación](../design/exportacion_diagramas.md). Después sincroniza
la copia pública desde la raíz del repositorio:

```bash
cp design/arquitectura.svg docs/assets/arquitectura.svg
```

Conserva la proporción del SVG al actualizar sus dimensiones en `docs/index.html`.
