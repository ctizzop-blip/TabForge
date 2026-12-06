<#
.SYNOPSIS
  Build TabForge for Windows 11 (x64):
    build\dist\TabForge\                        PyInstaller onedir build
    dist\TabForge-1.0.0-Windows11-Setup.exe     Inno Setup installer (Start Menu shortcut, uninstaller)
    dist\usb\TabForge-Windows11-v1.0.0\         portable folder (data\ next to TabForge.exe)
    dist\TabForge-Windows11-v1.0.0-portable.zip

.PARAMETER SkipDeps   reuse .venv-build
.PARAMETER Cuda       bundle CUDA torch (adds ~2.5 GB)
.PARAMETER NoInstaller  skip Inno Setup

  Needs: Python 3.11 x64 (py -3.11), Inno Setup 6 (installed automatically with
  winget/choco if missing), internet access for the first build.
#>
param([switch]$SkipDeps, [switch]$Cuda, [switch]$NoInstaller)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$Root = (Get-Location).Path
$Version = (Select-String -Path "src\tabforge\__init__.py" -Pattern '__version__ = "(.+?)"').Matches[0].Groups[1].Value
$Edition = "Windows11"
$Venv = Join-Path $Root ".venv-build"
function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Run($exe, [string[]]$a) { & $exe @a; if ($LASTEXITCODE -ne 0) { throw "$exe $($a -join ' ') failed ($LASTEXITCODE)" } }

Step "TabForge $Version - $Edition build"
# Find Python 3.11: the "py" launcher first, then python.exe on PATH.
$PyExe = $null; $PyArgs = @()
if ((Get-Command py -ErrorAction SilentlyContinue) -and ((& py -3.11 -c "import sys;print(sys.version_info[:2]==(3,11))" 2>$null) -eq "True")) {
    $PyExe = "py"; $PyArgs = @("-3.11")
} elseif ((Get-Command python -ErrorAction SilentlyContinue) -and ((& python -c "import sys;print(sys.version_info[:2]==(3,11))" 2>$null) -eq "True")) {
    $PyExe = "python"
}
if (-not $PyExe) { throw "Python 3.11 (64-bit) is required: https://www.python.org/downloads/ or 'winget install Python.Python.3.11'" }

if (-not $SkipDeps -or -not (Test-Path "$Venv\Scripts\python.exe")) {
    Step "Python environment"
    Run $PyExe ($PyArgs + @("-m", "venv", $Venv))
    $pyb = "$Venv\Scripts\python.exe"
    Run $pyb @("-m", "pip", "install", "-q", "--upgrade", "pip", "wheel")
    Run $pyb @("-m", "pip", "install", "-q", "-r", "requirements-dev.txt")
    Run $pyb @("-m", "pip", "install", "-q", "--no-deps", "-r", "requirements-nodeps.txt")
    if ($Cuda) { Run $pyb @("-m", "pip", "install", "-q", "--force-reinstall", "--no-deps", "torch==2.15.0", "--index-url", "https://download.pytorch.org/whl/cu128") }
    Run $pyb @("-m", "pip", "install", "-q", "--no-deps", "-e", ".")
}
$pyb = "$Venv\Scripts\python.exe"

Step "Models and ffmpeg"
Run $pyb @("scripts\fetch_models.py")
Run $pyb @("scripts\fetch_ffmpeg.py", "--platform", "windows")

Step "PyInstaller (onedir)"
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue "build\pyi", "build\dist\TabForge"
Run $pyb @("-m", "PyInstaller", "packaging\tabforge.spec", "--noconfirm", "--distpath", "build\dist", "--workpath", "build\pyi", "--log-level", "WARN")
$Bundle = Join-Path $Root "build\dist\TabForge"
Copy-Item -Recurse -Force "models" "$Bundle\models"
New-Item -ItemType Directory -Force "dist" | Out-Null

Step "Smoke test of the frozen CLI"
$tmp = Join-Path $env:TEMP "tabforge-buildtest"
New-Item -ItemType Directory -Force $tmp | Out-Null
Run $pyb @("-c", "import numpy as np, soundfile as sf; sr=44100; t=np.arange(sr)/sr; sf.write(r'$tmp\t.wav', 0.3*np.sin(2*np.pi*110*t)*np.exp(-2*t), sr)")
Run "$Bundle\tabforge-cli.exe" @("$tmp\t.wav", "--instrument", "bass", "--no-separation", "-q", "-o", "$tmp\t.txt")
Get-Content "$tmp\t.txt" | Select-Object -First 12

if (-not $NoInstaller) {
    Step "Inno Setup installer"
    $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) {
        Write-Host "Inno Setup not found, installing..."
        if (Get-Command winget -ErrorAction SilentlyContinue) { winget install --id JRSoftware.InnoSetup -e --silent --accept-package-agreements --accept-source-agreements | Out-Null }
        elseif (Get-Command choco -ErrorAction SilentlyContinue) { choco install innosetup -y --no-progress | Out-Null }
        $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
        if (-not $iscc) { throw "Inno Setup 6 is required: https://jrsoftware.org/isdl.php" }
    }
    Run $iscc @("/Q", "/DAppVersion=$Version", "/DSourceDir=$Bundle", "/DOutDir=$Root\dist", "packaging\windows\tabforge.iss")
    Write-Host "  dist\TabForge-$Version-Windows11-Setup.exe"
}

Step "Portable folder"
$UsbDir = "dist\usb\TabForge-$Edition-v$Version"
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $UsbDir
New-Item -ItemType Directory -Force $UsbDir | Out-Null
Copy-Item -Recurse -Force "$Bundle\*" $UsbDir
New-Item -ItemType Directory -Force "$UsbDir\data" | Out-Null
Set-Content -Path "$UsbDir\data\README.txt" -Value "TabForge portable data folder: settings.ini, logs\ and cache\ are kept here.`r`nDelete this folder's contents to reset TabForge." -Encoding UTF8
Copy-Item "packaging\windows\README-Windows.txt" $UsbDir
Run $pyb @("scripts\check_usb_layout.py", $UsbDir)
$zip = "dist\TabForge-$Edition-v$Version-portable.zip"
Remove-Item -Force -ErrorAction SilentlyContinue $zip
Run $pyb @("-c", "import shutil,sys; shutil.make_archive(sys.argv[1][:-4], 'zip', sys.argv[2], sys.argv[3])", $zip, "dist\usb", "TabForge-$Edition-v$Version")
Write-Host "  $UsbDir"
Write-Host "  $zip"

Step "Done"
Get-ChildItem dist | Format-Table Name, Length
