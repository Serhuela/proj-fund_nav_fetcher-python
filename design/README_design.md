# Diseño

Diagramas de arquitectura y clases. Edita las fuentes `.drawio` y exporta sus
SVG con Draw.io siguiendo [exportacion_diagramas.md](exportacion_diagramas.md).

- [Arquitectura](arquitectura.drawio): componentes y conexiones; [SVG](arquitectura.svg).
- [Clases](diagrama_clases.drawio): responsabilidades y relaciones; [SVG](diagrama_clases.svg).
## Exportar los diagramas a SVG

Desde la raíz del repositorio, con Draw.io Desktop instalado:

```bash
drawio -x -f svg -o "design/arquitectura.svg" "design/arquitectura.drawio"
drawio -x -f svg -o "design/diagrama_clases.svg" "design/diagrama_clases.drawio"
```

Es cómodo tener una exportación en SVG de los diagramas para poder verlos en el navegador.
