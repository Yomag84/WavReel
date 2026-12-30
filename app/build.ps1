# Builds the React UI and packages everything with PyInstaller.
#   .\build.ps1          -> dist\WavReel.exe                      (single portable exe)
#   .\build.ps1 -Folder  -> dist\WavReel\WavReel.exe (fast start-up)
param([switch]$Folder)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not (Test-Path 'ffmpeg\ffmpeg.exe')) {
    throw 'Put ffmpeg.exe, ffprobe.exe and their DLLs in the ffmpeg\ folder first (e.g. copy C:\ffmpeg\bin\*).'
}

Write-Host '== Preparing Python environment ==' -ForegroundColor Cyan
$py = '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { python -m venv .venv }
# --upgrade keeps yt-dlp current: sites change often and old versions stop working
& $py -m pip install --quiet --upgrade -r requirements.txt

Write-Host '== Generating icon ==' -ForegroundColor Cyan
& $py assets\make_icon.py
Copy-Item assets\icon.png ui\public\favicon.png -Force
Copy-Item assets\logo.svg ui\public\logo.svg -Force

Write-Host '== Building UI ==' -ForegroundColor Cyan
Push-Location ui
npm install      # quick when nothing changed
if ($LASTEXITCODE) { throw 'npm install failed' }
npm run build
if ($LASTEXITCODE) { throw 'UI build failed' }
Pop-Location

Write-Host '== Packaging exe ==' -ForegroundColor Cyan
$env:WAVREEL_ONEDIR = if ($Folder) { '1' } else { '' }
& $py -m PyInstaller --noconfirm --clean WavReel.spec
if ($LASTEXITCODE) { throw 'Packaging failed' }

$out = if ($Folder) { 'dist\WavReel\WavReel.exe' } else { 'dist\WavReel.exe' }
Write-Host "`nDone: $PSScriptRoot\$out" -ForegroundColor Green
