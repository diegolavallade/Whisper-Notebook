<#
.SYNOPSIS
Construye la distribución de escritorio de Whisper Notebook para Windows x64.

.DESCRIPTION
Compila la SPA y el launcher, verifica cada dependencia descargada, prepara
Python/FFmpeg/whisper.cpp y genera un paquete portable y un instalador Inno
Setup. Los modelos se descargan durante la instalación, no durante el build.

.PARAMETER SkipTests
Omite las pruebas automatizadas.

.PARAMETER SkipDownloads
Prohíbe la red. Todas las dependencias deben existir ya en artifacts/windows/cache.

.PARAMETER SkipInstaller
Prepara el stage y el ZIP portable sin invocar Inno Setup.

.PARAMETER SkipPortable
Omite el ZIP portable y genera solamente el stage y, salvo SkipInstaller, el instalador.

.PARAMETER WithoutAdvancedEngine
No incorpora whisper-ctranslate2/CTranslate2 al stage.
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$SkipDownloads,
    [switch]$SkipInstaller,
    [switch]$SkipPortable,
    [switch]$WithoutAdvancedEngine
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$PackagingDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = [IO.Path]::GetFullPath((Join-Path $PackagingDirectory "..\.."))
$Artifacts = Join-Path $Root "artifacts\windows"
$Cache = Join-Path $Artifacts "cache"
$Work = Join-Path $Artifacts "work"
$Stage = Join-Path $Artifacts "stage"
$Release = Join-Path $Root "release\windows"
$DependenciesPath = Join-Path $PackagingDirectory "dependencies.json"
$RequirementsPath = Join-Path $PackagingDirectory "requirements-advanced.txt"
$InstallerScript = Join-Path $PackagingDirectory "WhisperNotebook.iss"
$DesktopProject = Join-Path $Root "desktop\WhisperNotebook.Desktop\WhisperNotebook.Desktop.csproj"
$Package = Get-Content -LiteralPath (Join-Path $Root "package.json") -Raw -Encoding utf8 | ConvertFrom-Json
$Version = [string]$Package.version
$DependencyManifest = Get-Content -LiteralPath $DependenciesPath -Raw -Encoding utf8 | ConvertFrom-Json

function Assert-ChildPath {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Parent
    )
    $fullPath = [IO.Path]::GetFullPath($Path)
    $fullParent = [IO.Path]::GetFullPath($Parent).TrimEnd([IO.Path]::DirectorySeparatorChar)
    $prefix = $fullParent + [IO.Path]::DirectorySeparatorChar
    if ($fullPath -ne $fullParent -and -not $fullPath.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "La ruta '$fullPath' queda fuera de '$fullParent'."
    }
    return $fullPath
}

function Reset-WorkspaceDirectory {
    param([Parameter(Mandatory = $true)][string]$Path)
    $safePath = Assert-ChildPath -Path $Path -Parent $Artifacts
    if (Test-Path -LiteralPath $safePath) {
        for ($attempt = 1; $attempt -le 5; $attempt++) {
            try {
                Remove-Item -LiteralPath $safePath -Recurse -Force
                break
            }
            catch {
                if ($attempt -eq 5) {
                    throw
                }
                Start-Sleep -Milliseconds (250 * $attempt)
            }
        }
    }
    New-Item -ItemType Directory -Path $safePath -Force | Out-Null
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "'$FilePath' terminó con código $LASTEXITCODE."
    }
}

function Get-VerifiedDependency {
    param([Parameter(Mandatory = $true)]$Dependency)
    $target = Assert-ChildPath -Path (Join-Path $Cache ([string]$Dependency.fileName)) -Parent $Cache
    $expectedHash = ([string]$Dependency.sha256).ToLowerInvariant()
    $valid = $false
    if (Test-Path -LiteralPath $target) {
        $actualHash = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant()
        $valid = $actualHash -eq $expectedHash
        if (-not $valid) {
            Remove-Item -LiteralPath $target -Force
        }
    }
    if (-not $valid) {
        if ($SkipDownloads) {
            throw "Falta la dependencia verificada '$($Dependency.fileName)' en $Cache."
        }
        Write-Host "Descargando $($Dependency.name) $($Dependency.version)..."
        $temporary = "$target.download"
        if (Test-Path -LiteralPath $temporary) {
            Remove-Item -LiteralPath $temporary -Force
        }
        $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
        if ($curl) {
            Invoke-Checked -FilePath $curl.Source -Arguments @(
                "--fail",
                "--location",
                "--retry", "3",
                "--retry-delay", "2",
                "--connect-timeout", "30",
                "--output", $temporary,
                ([string]$Dependency.url)
            )
        }
        else {
            Invoke-WebRequest -UseBasicParsing -Uri ([string]$Dependency.url) -OutFile $temporary
        }
        $actualSize = (Get-Item -LiteralPath $temporary).Length
        if ($actualSize -ne [long]$Dependency.size) {
            Remove-Item -LiteralPath $temporary -Force
            throw "El tamaño de '$($Dependency.fileName)' no coincide: $actualSize."
        }
        $actualHash = (Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actualHash -ne $expectedHash) {
            Remove-Item -LiteralPath $temporary -Force
            throw "El hash SHA-256 de '$($Dependency.fileName)' no coincide."
        }
        Move-Item -LiteralPath $temporary -Destination $target
    }
    return $target
}

function Enable-EmbeddedPythonSitePackages {
    param([Parameter(Mandatory = $true)][string]$PythonDirectory)
    $pth = Get-ChildItem -LiteralPath $PythonDirectory -Filter "python*._pth" -File | Select-Object -First 1
    if (-not $pth) {
        throw "El paquete embebido de Python no contiene un archivo ._pth."
    }
    New-Item -ItemType Directory -Path (Join-Path $PythonDirectory "Lib\site-packages") -Force | Out-Null
    @(
        "python312.zip"
        "."
        "Lib\site-packages"
        "Lib\site-packages\src"
        "import site"
    ) | Set-Content -LiteralPath $pth.FullName -Encoding ascii
}

function Remove-PythonCaches {
    param([Parameter(Mandatory = $true)][string]$Path)
    Get-ChildItem -LiteralPath $Path -Directory -Filter "__pycache__" -Recurse | ForEach-Object {
        $safeCache = Assert-ChildPath -Path $_.FullName -Parent $Path
        Remove-Item -LiteralPath $safeCache -Recurse -Force
    }
    Get-ChildItem -LiteralPath $Path -File -Filter "*.pyc" -Recurse | Remove-Item -Force
}

function Find-InnoCompiler {
    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 7\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 7\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 7\ISCC.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }
    $command = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    return if ($command) { $command.Source } else { $null }
}

New-Item -ItemType Directory -Path $Artifacts, $Cache, $Release -Force | Out-Null
Reset-WorkspaceDirectory -Path $Work
Reset-WorkspaceDirectory -Path $Stage
Set-Location $Root

if (-not (Test-Path -LiteralPath (Join-Path $Root "node_modules"))) {
    Invoke-Checked -FilePath "npm.cmd" -Arguments @("ci")
}
Invoke-Checked -FilePath "npm.cmd" -Arguments @("run", "build")

if (-not $SkipTests) {
    Invoke-Checked -FilePath "npm.cmd" -Arguments @("test")
    Invoke-Checked -FilePath "python" -Arguments @("-m", "unittest", "discover", "-s", "tests/python", "-p", "test_*.py")
}

$packages = $DependencyManifest.packages
$pythonArchive = Get-VerifiedDependency -Dependency $packages.python
$ffmpegArchive = Get-VerifiedDependency -Dependency $packages.ffmpeg
$whisperArchive = Get-VerifiedDependency -Dependency $packages.whisperCpp
$webViewBootstrapper = Get-VerifiedDependency -Dependency $packages.webView2

$publishDirectory = Join-Path $Work "publish"
New-Item -ItemType Directory -Path $publishDirectory -Force | Out-Null
Invoke-Checked -FilePath "dotnet" -Arguments @(
    "publish",
    $DesktopProject,
    "-c", "Release",
    "-r", "win-x64",
    "--self-contained", "true",
    "-p:PublishSingleFile=true",
    "-p:IncludeNativeLibrariesForSelfExtract=true",
    "-p:DebugType=None",
    "-p:DebugSymbols=false",
    "-o", $publishDirectory
)
Copy-Item -Path (Join-Path $publishDirectory "*") -Destination $Stage -Recurse -Force
Get-ChildItem -LiteralPath $Stage -Filter "*.xml" -File | Remove-Item -Force

$appDirectory = Join-Path $Stage "resources\app"
New-Item -ItemType Directory -Path $appDirectory -Force | Out-Null
Invoke-Checked -FilePath "python" -Arguments @(
    "scripts/package_tapp.py",
    "--out", (Join-Path $appDirectory "WhisperNotebook.tapp")
)

$backendDirectory = Join-Path $Stage "resources\backend"
New-Item -ItemType Directory -Path $backendDirectory -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $Root "runtime") -Destination $backendDirectory -Recurse -Force
Remove-PythonCaches -Path $backendDirectory

$pythonDirectory = Join-Path $Stage "resources\python"
New-Item -ItemType Directory -Path $pythonDirectory -Force | Out-Null
Expand-Archive -LiteralPath $pythonArchive -DestinationPath $pythonDirectory -Force
Enable-EmbeddedPythonSitePackages -PythonDirectory $pythonDirectory

if (-not $WithoutAdvancedEngine) {
    Write-Host "Preparando el motor local avanzado..."
    $advancedPython = Join-Path $Stage "resources\advanced-python"
    Copy-Item -LiteralPath $pythonDirectory -Destination $advancedPython -Recurse -Force
    $advancedPythonExe = Join-Path $advancedPython "python.exe"
    Invoke-Checked -FilePath "python" -Arguments @(
        "-m", "pip",
        "--python", $advancedPythonExe,
        "install",
        "--require-hashes",
        "--only-binary=:all:",
        "--no-compile",
        "--no-warn-script-location",
        "--disable-pip-version-check",
        "-r", $RequirementsPath
    )
    Invoke-Checked -FilePath $advancedPythonExe -Arguments @(
        "-c",
        "import ctranslate2, faster_whisper, whisper_ctranslate2; print('advanced-engine-ok')"
    )
    Remove-PythonCaches -Path $advancedPython
    $advancedScripts = Join-Path $advancedPython "Scripts"
    if (Test-Path -LiteralPath $advancedScripts) {
        $safeScripts = Assert-ChildPath -Path $advancedScripts -Parent $advancedPython
        Remove-Item -LiteralPath $safeScripts -Recurse -Force
    }
}

$ffmpegWork = Join-Path $Work "ffmpeg"
New-Item -ItemType Directory -Path $ffmpegWork -Force | Out-Null
Expand-Archive -LiteralPath $ffmpegArchive -DestinationPath $ffmpegWork -Force
$ffmpegExe = Get-ChildItem -LiteralPath $ffmpegWork -Filter "ffmpeg.exe" -File -Recurse | Select-Object -First 1
if (-not $ffmpegExe) {
    throw "No se encontró ffmpeg.exe en el paquete verificado."
}
$ffmpegDestination = Join-Path $backendDirectory "tools\ffmpeg\bin"
New-Item -ItemType Directory -Path $ffmpegDestination -Force | Out-Null
Get-ChildItem -LiteralPath $ffmpegExe.Directory.FullName -File |
    Where-Object { $_.Extension -eq ".dll" -or $_.Name -in @("ffmpeg.exe", "ffprobe.exe") } |
    Copy-Item -Destination $ffmpegDestination -Force
Get-ChildItem -LiteralPath $ffmpegWork -File -Recurse |
    Where-Object { $_.Name -match "^(LICENSE|COPYING|README)" } |
    Copy-Item -Destination (Split-Path -Parent $ffmpegDestination) -Force

$whisperWork = Join-Path $Work "whisper-cpp"
New-Item -ItemType Directory -Path $whisperWork -Force | Out-Null
Expand-Archive -LiteralPath $whisperArchive -DestinationPath $whisperWork -Force
$whisperExe = Get-ChildItem -LiteralPath $whisperWork -Filter "whisper-cli.exe" -File -Recurse | Select-Object -First 1
if (-not $whisperExe) {
    throw "No se encontró whisper-cli.exe en el paquete verificado."
}
$whisperDestination = Join-Path $backendDirectory "tools\whisper.cpp"
New-Item -ItemType Directory -Path $whisperDestination -Force | Out-Null
Get-ChildItem -LiteralPath $whisperExe.Directory.FullName -File |
    Where-Object { $_.Extension -eq ".dll" -or $_.Name -eq "whisper-cli.exe" } |
    Copy-Item -Destination $whisperDestination -Force
Get-ChildItem -LiteralPath $whisperWork -File -Recurse |
    Where-Object { $_.Name -match "^(LICENSE|COPYING|README)" } |
    Copy-Item -Destination $whisperDestination -Force

$resourcesDirectory = Join-Path $Stage "resources"
Copy-Item -LiteralPath $DependenciesPath -Destination (Join-Path $resourcesDirectory "dependencies.json") -Force
Copy-Item -LiteralPath (Join-Path $PackagingDirectory "model-catalog.json") -Destination (Join-Path $resourcesDirectory "model-catalog.json") -Force
Copy-Item -LiteralPath (Join-Path $PackagingDirectory "THIRD-PARTY-NOTICES.txt") -Destination (Join-Path $Stage "THIRD-PARTY-NOTICES.txt") -Force

$prerequisitesDirectory = Join-Path $Stage "prerequisites"
New-Item -ItemType Directory -Path $prerequisitesDirectory -Force | Out-Null
Copy-Item -LiteralPath $webViewBootstrapper -Destination (Join-Path $prerequisitesDirectory "MicrosoftEdgeWebview2Setup.exe") -Force

if (-not $SkipPortable) {
    $portablePath = Join-Path $Release "WhisperNotebook-$Version-win-x64-portable.zip"
    if (Test-Path -LiteralPath $portablePath) {
        Remove-Item -LiteralPath $portablePath -Force
    }
    $tar = Get-Command tar.exe -ErrorAction SilentlyContinue
    if ($tar) {
        Push-Location $Stage
        try {
            Invoke-Checked -FilePath $tar.Source -Arguments @(
                "-a",
                "-c",
                "-f", $portablePath,
                "--exclude=prerequisites",
                "."
            )
        }
        finally {
            Pop-Location
        }
    }
    else {
        $portableItems = Get-ChildItem -LiteralPath $Stage | Where-Object { $_.Name -ne "prerequisites" }
        Compress-Archive -Path $portableItems.FullName -DestinationPath $portablePath -CompressionLevel Optimal
    }
    Write-Host "Portable creado: $portablePath"
    $portableHash = (Get-FileHash -LiteralPath $portablePath -Algorithm SHA256).Hash.ToLowerInvariant()
    "$portableHash *$(Split-Path -Leaf $portablePath)" |
        Set-Content -LiteralPath "$portablePath.sha256" -Encoding ascii
}

if (-not $SkipInstaller) {
    $innoCompiler = Find-InnoCompiler
    if (-not $innoCompiler) {
        throw "No se encontró ISCC.exe. Instala Inno Setup 7 o usa -SkipInstaller."
    }
    $advancedDefine = if ($WithoutAdvancedEngine) { "0" } else { "1" }
    Invoke-Checked -FilePath $innoCompiler -Arguments @(
        "/DAppVersion=$Version",
        "/DStageDir=$Stage",
        "/DOutputDir=$Release",
        "/DAdvancedEngineAvailable=$advancedDefine",
        $InstallerScript
    )
    $installerPath = Join-Path $Release "WhisperNotebook-Setup-$Version-win-x64.exe"
    $installerHash = (Get-FileHash -LiteralPath $installerPath -Algorithm SHA256).Hash.ToLowerInvariant()
    "$installerHash *$(Split-Path -Leaf $installerPath)" |
        Set-Content -LiteralPath "$installerPath.sha256" -Encoding ascii
}

Write-Host "Distribución de Windows terminada."
