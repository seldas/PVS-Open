<#
.SYNOPSIS
    Build release artifacts for PVS-Open (PVS-Open.exe, Windows Portable ZIP, Cross-Platform Python Wheel, and optional User-Scope Setup.exe).
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "[1/6] Building lightweight React frontend..."
Push-Location (Join-Path $Root "frontend")
npm run build
if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
Pop-Location

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    throw "Virtual environment not found at $Py. Run: python -m venv .venv"
}

Write-Host "[2/6] Running backend test suite..."
& $Py -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Pytest failed." }

Write-Host "[3/6] Ensuring build dependencies are installed..."
& $Py -m pip install -q -e ".[build]"
if ($LASTEXITCODE -ne 0) { throw "Failed to install build dependencies." }

$ReleaseDir = Join-Path $Root "releases"
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null
$Version = (& $Py -c "import pvs_open; print(pvs_open.__version__)").Trim()

Write-Host "[4/6] Building cross-platform Python wheel (macOS / Linux / Windows)..."
Get-ChildItem -Path $ReleaseDir -Filter "pvs_open-$Version-*.whl" -ErrorAction SilentlyContinue | Remove-Item -Force
& $Py -m pip wheel --no-deps --wheel-dir $ReleaseDir $Root
if ($LASTEXITCODE -ne 0) { throw "Wheel build failed." }
Write-Host "Created wheel: $ReleaseDir\pvs_open-$Version-py3-none-any.whl"

Write-Host "[5/6] Building standalone PVS-Open onedir bundle (no UPX)..."
& $Py -m PyInstaller --noconfirm --clean (Join-Path $Root "packaging\pvs_open.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$ZipPath = Join-Path $ReleaseDir "PVS-Open-$Version-win64-portable.zip"
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
& $Py -c "import pathlib, zipfile; root=pathlib.Path(r'dist\PVS-Open'); z=zipfile.ZipFile(r'$ZipPath', 'w', zipfile.ZIP_DEFLATED); [z.write(p, p.relative_to(root).as_posix()) for p in sorted(root.rglob('*')) if p.is_file()]; z.write('README.md', 'README.md'); z.close()"
if ($LASTEXITCODE -ne 0) { throw "Failed to create portable ZIP." }
Write-Host "Created portable release: $ZipPath"

Write-Host "[6/6] Checking for Inno Setup compiler (ISCC.exe)..."
$Iscc = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
if (-not $Iscc) {
    $DefaultIscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
    if (Test-Path $DefaultIscc) { $Iscc = $DefaultIscc }
}
if ($Iscc) {
    & $Iscc (Join-Path $Root "packaging\installer.iss")
    Write-Host "Created user-scope installer in $ReleaseDir"
} else {
    Write-Host "Inno Setup (ISCC.exe) not found; skipped Setup.exe (portable ZIP and PVS-Open.exe are ready)."
}
