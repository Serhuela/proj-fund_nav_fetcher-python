# Exportar los diagramas

Edita el `.drawio` y genera su SVG con Draw.io. No edites el SVG manualmente.

Desde la raíz del repositorio, con Draw.io Desktop instalado:

```bash
drawio -x -f svg --embed-diagram -b 20 -o "design/arquitectura.svg" "design/arquitectura.drawio"
drawio -x -f svg --embed-diagram -b 20 -o "design/diagrama_clases.svg" "design/diagrama_clases.drawio"
```

`--embed-diagram` incorpora la fuente editable en el SVG y `-b 20` añade un
margen alrededor del contenido.

### Draw.io instalado desde Microsoft Store

Desde PowerShell, situado en la raíz del repositorio, localiza el ejecutable
sin fijar la versión del paquete y espera a que termine cada exportación:

```powershell
$drawioPackage = Get-AppxPackage draw.io.draw.ioDiagrams
$drawioExe = Join-Path $drawioPackage.InstallLocation 'app\draw.io.exe'
$repositoryPath = (Get-Location).Path

foreach ($diagramName in @('arquitectura', 'diagrama_clases')) {
    $sourcePath = Join-Path $repositoryPath "design\$diagramName.drawio"
    $outputPath = Join-Path $repositoryPath "design\$diagramName.svg"
    $exportArguments = "-x -f svg --embed-diagram -b 20 -o `"$outputPath`" `"$sourcePath`""
    $exportProcess = Start-Process -FilePath $drawioExe -ArgumentList $exportArguments -Wait -PassThru
    if ($exportProcess.ExitCode -ne 0) {
        throw "Falló la exportación de $diagramName"
    }
}
```

Para un repositorio en WSL, PowerShell admite su ruta UNC, por ejemplo
`\\wsl.localhost\Ubuntu\home\usuario\proyecto`. Desde Bash, `wslpath -w "$PWD"`
permite obtener la ruta Windows del directorio actual.

### Exportación desde la interfaz gráfica

En la interfaz gráfica, abre el `.drawio` y selecciona **File > Export as > SVG**.
Guarda el SVG en la misma carpeta y con el mismo nombre base que la fuente.
