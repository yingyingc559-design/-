$ErrorActionPreference='Stop'
Set-Location (Split-Path $PSScriptRoot)
$python="$PWD/.venv/Scripts/python.exe"
$env:PYTHONUTF8='1'
$env:PYTHONPATH="$PWD/src"
& $python -m compileall -q src
if ($LASTEXITCODE) {throw 'compileall'}
& $python -m ruff check src --select E9,F63,F7,F82
if ($LASTEXITCODE) {throw 'lint'}
& $python tools/check.py
if ($LASTEXITCODE) {throw 'version or registry'}
& $python tools/test.py
if ($LASTEXITCODE) {throw 'pytest'}
