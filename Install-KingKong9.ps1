[CmdletBinding()]
param(
    [string]$Serial,
    [string]$Work = (Join-Path $env:USERPROFILE 'HakiOS-KingKong9-private'),
    [string]$Adb = 'adb',
    [string]$Fastboot = 'fastboot',
    [ValidateSet(180, 300, 900)][int]$Seconds = 300,
    [switch]$ComponentsOnly,
    [switch]$Offline,
    [switch]$Install
)
$ErrorActionPreference = 'Stop'
if ($ComponentsOnly -and $Install) { throw 'ComponentsOnly cannot install.' }
if (-not $ComponentsOnly -and -not $Serial) { throw 'Supply -Serial for your prepared rooted V33 phone, or use -ComponentsOnly.' }
$hostPython = (Get-Command python.exe -ErrorAction Stop).Source
& $hostPython -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10+ required"'
if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.10 or newer first.' }
$environmentDir = Join-Path $env:LOCALAPPDATA 'HakiOS-KingKong9\builder-env'
$builderPython = Join-Path $environmentDir 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $builderPython)) {
    if (Test-Path -LiteralPath $environmentDir) { throw 'Partial Python environment exists; preserve it and inspect before retrying.' }
    & $hostPython -m venv $environmentDir
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the private Python environment.' }
}
& $builderPython -E -c 'import importlib.util, sys; ok = all(importlib.util.find_spec(x) for x in ("PIL", "unicorn")); sys.exit(0 if ok and __import__("unicorn").__version__ == "2.1.4" else 1)'
if ($LASTEXITCODE -ne 0) {
    if ($Offline) { throw 'Offline mode needs Pillow and Unicorn 2.1.4 already installed in the private environment.' }
    & $builderPython -m pip install 'unicorn==2.1.4' Pillow
    if ($LASTEXITCODE -ne 0) { throw 'Could not install builder dependencies.' }
}
$arguments = @('-E', (Join-Path $PSScriptRoot 'tools\setup_port.py'), '--work', $Work, '--seconds', "$Seconds", '--adb', $Adb, '--fastboot', $Fastboot)
if ($Serial) { $arguments += @('--serial', $Serial) }
if ($ComponentsOnly) { $arguments += '--components-only' }
if ($Offline) { $arguments += '--offline' }
if ($Install) { $arguments += '--install' }
& $builderPython @arguments
if ($LASTEXITCODE -ne 0) { throw 'Setup stopped. Keep the private workspace and follow QUICKSTART.md / INSTALLER.md.' }
