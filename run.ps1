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
