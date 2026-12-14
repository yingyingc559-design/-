param([string]$Artifacts=$PSScriptRoot,[string]$Results="$env:TEMP\AtlasSmokeResults")
$ErrorActionPreference='Stop'
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::UserInteractive) {throw 'Requires a clean interactive Windows desktop'}
$Artifacts=(Resolve-Path $Artifacts).Path
$installedHome="$env:LOCALAPPDATA\ResearchAtlas"
$menu="$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Research Atlas\Research Atlas.lnk"
if ((Test-Path $installedHome) -or (Test-Path $menu) -or (Get-Process ResearchAtlas -ErrorAction SilentlyContinue)) {throw 'Use a fresh Windows test account'}
New-Item -ItemType Directory $Results -Force | Out-Null
Start-Transcript -Path "$Results/smoke.log"
$base=Join-Path $env:TEMP ("图书馆 验收 "+[guid]::NewGuid())
$install="$base\当前用户 安装版"
$portable="$base\独立 便携版"
New-Item -ItemType Directory $base | Out-Null
Set-Location $base
foreach ($line in (Get-Content -Encoding utf8 "$Artifacts/SHA256SUMS.txt")) {
    if ($line -notmatch '^([0-9a-f]{64})  (.+)$') {throw 'Invalid manifest'}
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $Artifacts $Matches[2])).Hash -ne $Matches[1]) {throw "Hash mismatch $line"}
}
$env:PYTHONPATH=$null
$env:PYTHONHOME=$null
$env:QT_QPA_PLATFORM='windows'
$env:RA_NO_OCR='1'
$env:RA_NO_AI='1'
$env:RA_NETWORK='0'
$env:RA_AI_KEY=$null
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
$shell=New-Object -ComObject WScript.Shell
function Invoke-CheckedProcess([string]$File,[string]$Arguments) {
    $p=Start-Process -FilePath $File -ArgumentList $Arguments -PassThru
    if (-not $p.WaitForExit(180000)) {throw "Timeout $File"}
    if ($p.ExitCode -ne 0) {throw "Exit $($p.ExitCode) $File"}
}
function Test-Atlas([string]$Exe,[string]$Name,[string]$Mode) {
    $output="$Results\$Name.json"
    Invoke-CheckedProcess $Exe "$Mode --report `"$output`""
    $result=Get-Content -Encoding UTF8 -Raw $output|ConvertFrom-Json
    if (-not $result.ok) {throw "Report $Name"}
    if ($Mode.StartsWith('--self-test') -and ($result.hit.start -ne 5 -or $result.hit.end -ne 7 -or $result.hit.label -ne '十二' -or $result.steps.Count -lt 5)) {throw 'Citation or restoration'}
    return $result
}
function Test-Desktop([string]$Path,[string]$Name) {
    Start-Process $Path
    $p=$null
    for ($n=0;$n -lt 90;$n++) {
        Start-Sleep -Seconds 1
        $p=Get-Process ResearchAtlas -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowHandle -ne 0} | Select-Object -First 1
        if ($p -and $p.MainWindowTitle -like '*欢迎*') {
            if (-not $shell.AppActivate($p.Id)) {throw 'Cannot activate first run'}
            Start-Sleep -Milliseconds 350
            $shell.SendKeys('{ENTER}')
            continue
        }
        if ($p -and $p.MainWindowTitle -like 'Research Atlas*研究工作台*') {break}
    }
    if (-not $p -or $p.MainWindowTitle -notlike 'Research Atlas*研究工作台*') {throw 'Visible main window missing'}
    if (-not $shell.AppActivate($p.Id)) {throw 'No foreground desktop'}
    Start-Sleep -Milliseconds 600
    $shell.SendKeys('^k')
    $shell.SendKeys('history{ENTER}')
    Start-Sleep -Seconds 2
    $bounds=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp=[System.Drawing.Bitmap]::new($bounds.Width,$bounds.Height)
    $g=[System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($bounds.Location,[System.Drawing.Point]::Empty,$bounds.Size)
    $bmp.Save("$Results\$Name.png",[System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose()
    $bmp.Dispose()
    if (-not $p.CloseMainWindow() -or -not $p.WaitForExit(30000) -or $p.ExitCode -ne 0) {throw 'Close failed'}
}
try {
    Invoke-CheckedProcess "$Artifacts\ResearchAtlas-Setup.exe" "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$install`" /LOG=`"$Results\install.log`""
    if (-not (Test-Path $menu)) {throw 'Missing Start menu link'}
    Test-Desktop $menu 'start-menu'
    $exe="$install\ResearchAtlas.exe"
    $info=Test-Atlas $exe 'installed' '--diagnostics'
    if ($info.portable -or $info.library -ne "$installedHome\data") {throw 'Installation root'}
    $db=Join-Path $info.library 'atlas.sqlite3'
    if (-not (Test-Path $db)) {throw 'Missing database'}
    foreach ($scale in '1','1.25','1.5','2') {
        $env:QT_SCALE_FACTOR=$scale
        $null=Test-Atlas $exe "installed-$scale" "--self-test --data-dir `"$base\临时 资料库`" --screenshots `"$Results\dpi-$scale`""
    }
    $env:QT_SCALE_FACTOR='1'
    Test-Desktop $menu 'restarted'
    $before=(Get-FileHash $db).Hash
    Invoke-CheckedProcess "$install\unins000.exe" "/VERYSILENT /NORESTART /LOG=`"$Results\uninstall.log`""
    if ((Test-Path $exe) -or (Test-Path $menu) -or (Get-FileHash $db).Hash -ne $before) {throw 'Uninstall retention'}
    Expand-Archive "$Artifacts\ResearchAtlas-Portable.zip" $portable
    $exe="$portable\ResearchAtlas.exe"
    $info=Test-Atlas $exe 'portable' '--diagnostics'
    if (-not $info.portable -or $info.library -ne "$portable\AtlasData\data") {throw 'Portable root'}
    Test-Desktop $exe 'portable-window'
    $null=Test-Atlas $exe 'portable-test' "--self-test --screenshots `"$Results\portable`""
    if ((Get-FileHash $db).Hash -ne $before) {throw 'Cross-library write'}
    'Passed'|Set-Content "$Results\outcome.txt"
} finally {
    if (Test-Path "$installedHome/logs") {Copy-Item "$installedHome/logs" "$Results/installed-logs" -Recurse -Force}
    if (Test-Path "$portable/AtlasData/logs") {Copy-Item "$portable/AtlasData/logs" "$Results/portable-logs" -Recurse -Force}
    Stop-Transcript
}
