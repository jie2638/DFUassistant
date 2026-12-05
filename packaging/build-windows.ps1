param(
    [Parameter(Mandatory=$true)][string]$ISCC,
    [string]$Python = "python.exe"
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$version = (Get-Content -LiteralPath (Join-Path $root 'VERSION') -Raw).Trim()
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid VERSION' }
$pythonHome = & $Python -I -B -c 'import platform, sys, tkinter; assert sys.platform == ''win32'' and platform.machine() == ''AMD64''; print(sys.base_prefix)'
if ($LASTEXITCODE -or !$pythonHome) { throw 'Install official x64 Windows Python with Tcl/Tk' }
$runtime = Join-Path $root ('build/windows-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Force -Path $runtime, (Join-Path $root 'dist')
foreach ($name in @('python.exe','pythonw.exe','python3.dll','LICENSE.txt')) {
    Copy-Item -LiteralPath (Join-Path $pythonHome $name) -Destination $runtime -Force
}
foreach ($pattern in @('python3*.dll','vcruntime*.dll')) {
    Get-ChildItem -LiteralPath $pythonHome -Filter $pattern -File | Copy-Item -Destination $runtime -Force
}
foreach ($folder in @('DLLs','Lib','tcl')) {
    $target = Join-Path $runtime $folder
    $null = New-Item -ItemType Directory -Force -Path $target
    $excluded = @('__pycache__','site-packages','test','idlelib','turtledemo','ensurepip','venv')
    $excludeFiles = @('*.pyc','*.lib','*_test*.pyd','_test*.pyd','*.eps')
    $null = & robocopy.exe (Join-Path $pythonHome $folder) $target /E /XJ /R:1 /W:1 /XD $excluded /XF $excludeFiles
    if ($LASTEXITCODE -ge 8) { throw "Copy failed: $folder" }
}
& (Join-Path $runtime 'python.exe') -E -s -B -c 'import tkinter, ctypes, socket; print(tkinter.TkVersion)'
if ($LASTEXITCODE) { throw 'Bundled runtime smoke test failed' }
& $ISCC /Qp "/DVersion=$version" "/DRuntimeDir=$runtime" (Join-Path $PSScriptRoot 'windows.iss')
if ($LASTEXITCODE) { throw 'Installer build failed' }
