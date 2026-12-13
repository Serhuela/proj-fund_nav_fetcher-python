# Credenciales de GitHub Actions

Inventario de secretos del despliegue y script interactivo para cargarlos en
GitHub Actions. La lista de nombres y descripciones está en
[github_actions_secrets.json](github_actions_secrets.json).

Su uso está en la [guía de producción](../guia_produccion.md#preparar-github-actions).

Con GitHub CLI y `jq` instalados y una sesión con permisos para administrar secretos:

```bash
gh auth login
bash ops/credentials/configure_github_secrets.sh
```

Los valores se introducen sin mostrarlos en pantalla. Enter conserva un secreto
existente; si todavía no existe, es obligatorio introducirlo. El tipo `standard` pide un valor; el tipo `ssh_key` pide la ruta al archivo de
clave privada SSH.
