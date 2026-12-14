$ErrorActionPreference='Stop'
Set-Location (Split-Path $PSScriptRoot)
& "$PSScriptRoot/setup-dev.ps1"
& "$PSScriptRoot/test.ps1"
& "$PSScriptRoot/build-windows.ps1"
$version=(Get-Content VERSION -Raw).Trim()
if (Test-Path release) {Move-Item release ("prior-release-"+[guid]::NewGuid())}
New-Item -Type Directory release | Out-Null
& "$PSScriptRoot/build-installer.ps1"
$python="$PWD/.venv/Scripts/python.exe"
& $python tools/release.py
if ($LASTEXITCODE) {throw 'archiving'}
