$ErrorActionPreference='Stop'
Set-Location (Split-Path $PSScriptRoot)
$compiler = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe","$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe","$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object {Test-Path $_} | Select-Object -First 1
if (-not $compiler) { $compiler=(Get-Command ISCC.exe -ErrorAction Stop).Source }
$version=(Get-Content VERSION -Raw).Trim()
if (-not (Test-Path dist/ResearchAtlas/ResearchAtlas.exe)) {throw 'Build onedir first'}
& $compiler "/DAtlasVersion=$version" packaging/ResearchAtlas.iss
if ($LASTEXITCODE -or -not (Test-Path release/ResearchAtlas-Setup.exe)) {throw 'Inno Setup failed'}
