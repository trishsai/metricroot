# Build Metricroot for Windows x64: tests the bundle, then makes a portable .zip
# and, when Inno Setup is installed, a setup .exe.
#
#   powershell -ExecutionPolicy Bypass -File app\packaging\build_windows.ps1
#
# NOT YET RUN ON WINDOWS. See docs/packaging.md.
$ErrorActionPreference = 'Stop'

$Packaging = $PSScriptRoot
$AppDir = Split-Path $Packaging -Parent
$Repo = Split-Path $AppDir -Parent
$Build = if ($env:METRICROOT_BUILD) { $env:METRICROOT_BUILD } else { Join-Path $env:LOCALAPPDATA 'metricroot-build' }
$Work = Join-Path $Build 'work'
$Dist = Join-Path $Build 'dist'
$Out = if ($env:METRICROOT_OUT) { $env:METRICROOT_OUT } else { Join-Path $Repo 'dist' }
$Venv = if ($env:METRICROOT_VENV) { $env:METRICROOT_VENV } else { Join-Path $Build 'venv' }
$SrcIn = if ($env:METRICROOT_SRC) { $env:METRICROOT_SRC } else { Join-Path $AppDir 'src' }
$Python = if ($env:PYTHON) { $env:PYTHON } else { 'python' }
$env:PYTHONPYCACHEPREFIX = Join-Path $Build 'pycache'
$env:PYINSTALLER_CONFIG_DIR = Join-Path $Build 'pyinstaller-config'

function Step($Name) { Write-Host "`n== $Name" }
function Assert-Ok($What) { if ($LASTEXITCODE -ne 0) { throw "$What failed with exit code $LASTEXITCODE" } }

Step 'Python environment'
$Py = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path $Py)) {
    & $Python -m venv $Venv; Assert-Ok 'venv'
}
& $Py -m pip install --disable-pip-version-check -q -r (Join-Path $Packaging 'requirements-build.txt'); Assert-Ok 'pip install'

Step 'Copy sources'
foreach ($Dir in @($Work, (Join-Path $Dist 'Metricroot'))) {
    if (Test-Path $Dir) { Remove-Item -Recurse -Force $Dir }
}
New-Item -ItemType Directory -Force -Path (Join-Path $Work 'src'), $Dist, $Out | Out-Null
robocopy (Join-Path $SrcIn 'metricroot') (Join-Path $Work 'src\metricroot') /E /XF '._*' '.DS_Store' /XD '__pycache__' /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "copying sources failed with robocopy exit code $LASTEXITCODE" }
$Src = Join-Path $Work 'src'
$Init = Get-Content -Raw (Join-Path $Src 'metricroot\__init__.py')
if ($Init -notmatch '__version__\s*=\s*"([^"]+)"') { throw 'no __version__ in metricroot/__init__.py' }
$Version = $Matches[1]
foreach ($Required in @('__main__.py', 'qml\Main.qml', 'bridge')) {
    if (-not (Test-Path (Join-Path $Src "metricroot\$Required"))) { throw "missing metricroot\$Required" }
}

Step 'DuckDB excel extension'
$env:METRICROOT_EXCEL_EXT = ''
if ($env:METRICROOT_BUNDLE_EXCEL -eq '1') {
    $ExtCache = Join-Path $Build 'ext'
    $ExtFile = & $Py -I (Join-Path $Packaging 'fetch_excel_extension.py') $ExtCache; Assert-Ok 'extension fetch'
    $Platform = Split-Path (Split-Path $ExtFile -Parent) -Leaf
    $DuckVersion = Split-Path (Split-Path (Split-Path $ExtFile -Parent) -Parent) -Leaf
    $Stage = Join-Path $Work "ext\$DuckVersion\$Platform"
    New-Item -ItemType Directory -Force -Path $Stage | Out-Null
    Copy-Item $ExtFile $Stage
    $env:METRICROOT_EXCEL_EXT = Join-Path $Work 'ext'
}

Step 'Version resource'
$Parts = @($Version.Split('.') | ForEach-Object { [int]($_ -replace '\D.*$', '') })
while ($Parts.Count -lt 4) { $Parts += 0 }
$Tuple = $Parts[0..3] -join ', '
$VersionFile = Join-Path $Work 'version_info.txt'
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($Tuple), prodvers=($Tuple), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Metricroot'),
      StringStruct('FileDescription', 'Metricroot'),
      StringStruct('FileVersion', '$Version'),
      StringStruct('InternalName', 'Metricroot'),
      StringStruct('OriginalFilename', 'Metricroot.exe'),
      StringStruct('ProductName', 'Metricroot'),
      StringStruct('ProductVersion', '$Version')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content -Encoding ascii $VersionFile
$env:METRICROOT_WIN_VERSION_FILE = $VersionFile

Step "PyInstaller $Version"
$PreviousSrc = $env:METRICROOT_SRC
$env:METRICROOT_SRC = $Src
try {
    Push-Location $Work
    & $Py -m PyInstaller --noconfirm --clean --log-level WARN --distpath $Dist --workpath (Join-Path $Work 'pyi') (Join-Path $Packaging 'metricroot.spec')
    Assert-Ok 'PyInstaller'
} finally {
    Pop-Location
    $env:METRICROOT_SRC = $PreviousSrc
}
$Bundle = Join-Path $Dist 'Metricroot'
$Exe = Join-Path $Bundle 'Metricroot.exe'
if (-not (Test-Path $Exe)) { throw 'no executable was produced' }

Step 'Smoke test from the bundle'
# A windowed executable has no stdout, so the result comes back through --report.
$Report = Join-Path $Work 'smoke.json'
$SmokeHome = Join-Path $Work 'smoke-home'
New-Item -ItemType Directory -Force -Path $SmokeHome | Out-Null
$PreviousHome = $env:METRICROOT_HOME
$env:METRICROOT_HOME = $SmokeHome
try {
    $Run = Start-Process -FilePath $Exe -ArgumentList '--smoke-test', '--report', "`"$Report`"" -PassThru
    $null = $Run.Handle   # keeps ExitCode readable after the process ends
    if (-not $Run.WaitForExit(180000)) { $Run.Kill(); throw 'smoke test timed out' }
} finally {
    $env:METRICROOT_HOME = $PreviousHome
}
if (Test-Path $Report) { Get-Content $Report }
if ($Run.ExitCode -ne 0) { throw "smoke test failed with exit code $($Run.ExitCode)" }

Step 'Package'
$Artifacts = @()
$Zip = Join-Path $Out "Metricroot-$Version-windows-x64.zip"
if (Test-Path $Zip) { Remove-Item -Force $Zip }
Compress-Archive -Path $Bundle -DestinationPath $Zip -CompressionLevel Optimal
$Artifacts += $Zip

$Iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $Iscc) {
    $Iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
}
if ($Iscc) {
    & $Iscc "/DAppVersion=$Version" "/DSourceDir=$Bundle" "/DOutputDir=$Out" (Join-Path $Packaging 'metricroot.iss'); Assert-Ok 'Inno Setup'
    $Artifacts += Join-Path $Out "Metricroot-$Version-windows-x64-setup.exe"
} else {
    Write-Host 'Inno Setup not found: only the portable zip was made.'
}

$Sums = $Artifacts | ForEach-Object { '{0}  {1}' -f (Get-FileHash $_ -Algorithm SHA256).Hash.ToLower(), (Split-Path $_ -Leaf) }
# LF endings so that `shasum -c` also accepts the file.
[IO.File]::WriteAllText((Join-Path $Out 'SHA256SUMS-windows'), (($Sums -join "`n") + "`n"))

Step 'Done'
$Size = (Get-ChildItem -Recurse -File $Bundle | Measure-Object Length -Sum).Sum
Write-Host ('bundle: {0:N0} MB' -f ($Size / 1MB))
$Artifacts | ForEach-Object { Write-Host ('{0}: {1:N1} MB' -f (Split-Path $_ -Leaf), ((Get-Item $_).Length / 1MB)) }
Write-Host 'signature: none (SmartScreen will warn)'
