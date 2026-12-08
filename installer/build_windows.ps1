param(
  [string]$PythonPath,
  [string]$Iscc
)
$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

if (-not $PythonPath) {
  uv sync --locked
  if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }
  $PythonPath = ".venv\Scripts\python.exe"
  uv pip install --python $PythonPath "pyinstaller==6.22.3"
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller installation failed" }
}

Write-Host "Building the bundled application..."
$env:PYINSTALLER_CONFIG_DIR = Join-Path $ProjectRoot "build\pyinstaller-cache"
& $PythonPath -m PyInstaller `
  --noconfirm --clean --windowed --onedir `
  --name PriceChangeExplainer `
  --paths src `
  --collect-all flask `
  --collect-all jinja2 `
  --collect-all werkzeug `
  --collect-all openpyxl `
  --collect-all rapidfuzz `
  --hidden-import scripts.comparison_report `
  --hidden-import scripts.data_quality_report `
  --add-data "src\price_change_explainer\templates;price_change_explainer\templates" `
  --add-data "src\price_change_explainer\static;price_change_explainer\static" `
  --add-data "config\vendor_aliases.csv;config" `
  --add-data "sample_data;sample_data" `
  launcher.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

Write-Host "[4/4] Building the Inno Setup installer..."
New-Item -ItemType Directory -Force -Path "installer\output" | Out-Null
$IsccCandidates = @(
  "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe",
  "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
  "$env:ProgramFiles\Inno Setup 7\ISCC.exe",
  "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
  "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)
if (-not $Iscc) {
  $Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Iscc) {
  $IsccCommand = Get-Command ISCC.exe -ErrorAction SilentlyContinue
  if ($IsccCommand) { $Iscc = $IsccCommand.Source }
}
if (-not $Iscc) {
  throw "Inno Setup 6 or 7 ISCC.exe was not found."
}
& $Iscc "installer\price-change-explainer.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed" }

Write-Host "Installer output: installer\output\PriceChangeExplainer-Setup-1.0.0.exe"

$Installer = "installer\output\PriceChangeExplainer-Setup-1.0.0.exe"
$Hash = (Get-FileHash -Algorithm SHA256 $Installer).Hash.ToLowerInvariant()
"$Hash  $(Split-Path $Installer -Leaf)" | Set-Content -Encoding ascii "$Installer.sha256"
