# Workflows

En esta carpeta se encuentran los workflows de GitHub Actions del repositorio.

- [unit-tests.yaml](unit-tests.yaml): ejecuta las unitarias tras un push a cualquier rama distinta de `main`, sin credenciales.
- [build-and-deploy.yaml](build-and-deploy.yaml): tras un push a `main`, ejecuta las mismas unitarias. Si pasan, publica la imagen Docker y la despliega en Bigoci.
