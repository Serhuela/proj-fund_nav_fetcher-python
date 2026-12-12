# Memoria técnica

Fuentes LaTeX y PDF de la memoria técnica del proyecto. `main.tex` incluye los
capítulos de `chapters/` y genera `main.pdf`.

La memoria reúne objetivo, arquitectura, consulta de proveedores, configuración,
pruebas, modelo de datos y despliegue. Edita los `.tex` y compila el documento
completo para mantener actualizado el PDF.

Desde esta carpeta, con una distribución TeX y `latexmk` instalados:

```bash
latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex
```

Los enlaces locales a diagramas se resuelven desde la ubicación de `main.pdf`.
Los archivos auxiliares de compilación están excluidos mediante `.gitignore`.
