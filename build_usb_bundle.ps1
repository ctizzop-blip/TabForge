<#
.SYNOPSIS
  Assemble the portable USB layout on Windows and zip it:
    README_FIRST.txt
    TabForge-Windows11-v<ver>\    (from build_windows.ps1)
    TabForge-LinuxMint-v<ver>\    (optional: a folder or the Linux USB zip from CI / build_linux.sh)
.EXAMPLE
  .\build_usb_bundle.ps1 -Linux path\to\TabForge-USB-v1.0.0-Linux.zip
#>
param([string]$Windows = "", [string]$Linux = "", [string]$Out = "")
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$Version = (Select-String -Path "src\tabforge\__init__.py" -Pattern '__version__ = "(.+?)"').Matches[0].Groups[1].Value
if (-not $Windows) { $Windows = "dist\usb\TabForge-Windows11-v$Version" }
$Stage = "build\usb_root\USB_ROOT"
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue "build\usb_root"
New-Item -ItemType Directory -Force $Stage | Out-Null
Copy-Item "packaging\usb\README_FIRST.txt" $Stage
if (-not (Test-Path $Windows)) { throw "Windows folder $Windows not found (run build_windows.ps1 first)" }
Copy-Item -Recurse $Windows "$Stage\TabForge-Windows11-v$Version"
$parts = "Windows"
if ($Linux) {
    if (Test-Path $Linux -PathType Container) { Copy-Item -Recurse $Linux "$Stage\TabForge-LinuxMint-v$Version" }
    else { Expand-Archive -Path $Linux -DestinationPath "build\usb_root\linux_zip" -Force
           Copy-Item -Recurse "build\usb_root\linux_zip\TabForge-LinuxMint-v$Version" "$Stage\" }
    $parts = "Windows-Linux"
}
$py = if (Test-Path ".venv-build\Scripts\python.exe") { ".venv-build\Scripts\python.exe" } else { "python" }
& $py scripts\check_usb_layout.py $Stage
if ($LASTEXITCODE -ne 0) { throw "USB layout check failed" }
if (-not $Out) { $Out = "dist\TabForge-USB-v$Version-$parts.zip" }
Remove-Item -Force -ErrorAction SilentlyContinue $Out
& $py -c "import shutil,sys; shutil.make_archive(sys.argv[1][:-4], 'zip', sys.argv[2])" $Out $Stage
Write-Host "USB bundle: $Out - extract its contents to the root of the USB drive."
