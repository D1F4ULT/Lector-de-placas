$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$userSite = python -c "import site; print(site.getusersitepackages())"
$userScripts = python -c "import sysconfig; print(sysconfig.get_path('scripts', 'nt_user'))"
$pyinstallerExe = Join-Path $userScripts "pyinstaller.exe"

if (-not (Test-Path $userSite)) {
    throw "No se encontró el directorio site-packages del usuario: $userSite"
}

if (-not (Test-Path $pyinstallerExe)) {
    throw "No se encontró PyInstaller en: $pyinstallerExe"
}

$env:PYTHONPATH = "$projectRoot;$userSite"

& $pyinstallerExe --noconfirm --clean "$projectRoot\LectorPlacas.spec"

if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "Ejecutable generado en:"
Write-Host "  $projectRoot\dist\LectorPlacasColombia\LectorPlacasColombia.exe"
