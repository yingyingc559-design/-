$ErrorActionPreference='Stop'
Set-Location (Split-Path $PSScriptRoot)
if (-not (Test-Path .venv/Scripts/python.exe)) {
    python -c 'import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize("P")==8'
    if ($LASTEXITCODE) { throw 'Select CPython 3.12 x64 on PATH' }
    python -m venv .venv
    if ($LASTEXITCODE) {throw 'venv'}
}
$python = "$PWD/.venv/Scripts/python.exe"
& $python -m pip install -r requirements.lock
if ($LASTEXITCODE) {throw 'dependency lock'}
& $python -m pip install --no-build-isolation --no-deps -e .
if ($LASTEXITCODE) {throw 'editable installation'}
& $python -m pip check
if ($LASTEXITCODE) {throw 'dependency conflict'}
