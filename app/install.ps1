# Installs WavReel for the current user (no administrator rights needed).
#   .\install.ps1             copies dist\WavReel and adds Start menu and desktop shortcuts
#   .\install.ps1 -Uninstall  removes them again; your settings and files are left alone
param([switch]$Uninstall)
$ErrorActionPreference = 'Stop'

$source = Join-Path $PSScriptRoot 'dist\WavReel'
$target = Join-Path $env:LOCALAPPDATA 'Programs\WavReel'
$exe = Join-Path $target 'WavReel.exe'
$shortcuts = @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')) |
    ForEach-Object { Join-Path $_ 'WavReel.lnk' }

if (-not $Uninstall -and -not (Test-Path "$source\WavReel.exe")) { throw 'Run .\build.ps1 -Folder first.' }
if (Get-Process WavReel -ErrorAction SilentlyContinue | Where-Object Path -eq $exe) { throw 'Close WavReel first.' }

if (Test-Path $target) {
    # only ever clear a folder that is recognisably a previous install
    if (-not (Test-Path $exe)) { throw "$target exists but is not a WavReel install; nothing was changed." }
    Remove-Item $target -Recurse -Force
}
if ($Uninstall) {
    $shortcuts | Where-Object { Test-Path $_ } | Remove-Item
    Write-Host 'WavReel was removed.'
    return
}

New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
Copy-Item $source $target -Recurse
$shell = New-Object -ComObject WScript.Shell
foreach ($path in $shortcuts) {
    $link = $shell.CreateShortcut($path)
    $link.TargetPath = $exe
    $link.WorkingDirectory = $target
    $link.Description = 'Convert video and audio, and download videos'
    $link.Save()
}
Write-Host "WavReel is installed in $target" -ForegroundColor Green
