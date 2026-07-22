<#
.SYNOPSIS
Compila, valida y empaqueta Whisper Notebook para TAPP Launcher.

.DESCRIPTION
Instala dependencias web si faltan, genera dist, ejecuta pruebas JavaScript y
Python salvo que se indique lo contrario, y finalmente crea el archivo .tapp.

.PARAMETER SkipTests
Omite las pruebas para producir un paquete local mas rapido.
#>
param(
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Test-Path -LiteralPath (Join-Path $Root "node_modules"))) {
    & npm.cmd install
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

& npm.cmd run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if (-not $SkipTests) {
    & npm.cmd test
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & python -m unittest discover -s tests/python -p "test_*.py"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

& python scripts/package_tapp.py
exit $LASTEXITCODE
