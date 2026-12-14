$ErrorActionPreference='Stop'
Set-Location (Split-Path $PSScriptRoot)
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) {throw 'Windows x64 required'}
$python="$PWD/.venv/Scripts/python.exe"
& $python -c 'import platform,sys; assert platform.machine()=="AMD64" and sys.version_info[:2]==(3,12)'
if ($LASTEXITCODE) {throw 'CPython 3.12 AMD64 required'}
& $python tools/licenses.py
if ($LASTEXITCODE) {throw 'licenses'}
& $python tools/icon.py
if ($LASTEXITCODE) {throw 'icon'}
& $python -m PyInstaller --noconfirm --clean packaging/ResearchAtlas.spec
if ($LASTEXITCODE) {throw 'PyInstaller'}
$dist="$PWD/dist/ResearchAtlas"
foreach ($name in 'ResearchAtlas.exe','python312.dll','qwindows.dll','Qt6Pdf.dll','atlas.svg','style.qss','005.sql','TSCharacters.txt','qtbase_zh_CN.qm','domains.json') {
    if (-not (Get-ChildItem -LiteralPath $dist -Filter $name -Recurse -File)) {throw "Resource missing $name"}
}
$env:PYTHONPATH=$null
$env:QT_QPA_PLATFORM='windows'
$report="$PWD/reports/frozen-windows.json"
$proc=Start-Process "$dist/ResearchAtlas.exe" -ArgumentList "--self-test --report `"$report`"" -PassThru -Wait
if ($proc.ExitCode -ne 0 -or -not (Get-Content $report -Raw | ConvertFrom-Json).ok) {throw 'Frozen check failed'}
$env:RA_REQUIRE_BUNDLE='1'
& $python -m pytest tests/windows -q --junitxml=reports/windows.xml
if ($LASTEXITCODE) {throw 'Windows bundle regression'}
