<#
.SYNOPSIS
Inicia el host local de Whisper Notebook.

.DESCRIPTION
Compila el frontend cuando dist no existe o se solicita expresamente y despues
ejecuta runtime/server.py desde la raiz del proyecto.

.PARAMETER Rebuild
Fuerza una nueva compilacion de la interfaz antes de iniciar.

.PARAMETER NoOpen
Evita que el host abra automaticamente el navegador.
#>
param(
    [switch]$Rebuild,
    [switch]$NoOpen
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if ($Rebuild -or -not (Test-Path -LiteralPath (Join-Path $Root "dist\index.html"))) {
    if (-not (Test-Path -LiteralPath (Join-Path $Root "node_modules"))) {
        & npm.cmd install
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$HostArgs = @("runtime/server.py")
if ($NoOpen) { $HostArgs += "--no-open" }
& python @HostArgs
exit $LASTEXITCODE
