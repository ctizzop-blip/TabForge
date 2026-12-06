; Inno Setup 6 script for TabForge - Windows 11 Edition.
; Compiled by build_windows.ps1:
;   ISCC.exe /DAppVersion=1.0.0 /DSourceDir=<repo>\build\dist\TabForge /DOutDir=<repo>\dist tabforge.iss

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\build\dist\TabForge"
#endif
#ifndef OutDir
  #define OutDir "..\..\dist"
#endif
#define AppName "TabForge"
#define AppEdition "Windows 11 Edition"

[Setup]
AppId={{6F0D6B9E-5C1B-4B8E-9C55-2A7B6A3F7E11}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion} - {#AppEdition}
AppPublisher=TabForge
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir={#OutDir}
OutputBaseFilename=TabForge-{#AppVersion}-Windows11-Setup
SetupIconFile=..\icons\tabforge-win.ico
UninstallDisplayIcon={app}\TabForge.exe
UninstallDisplayName={#AppName} {#AppVersion} - {#AppEdition}
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
; per-user install without admin rights is offered; admin installs go to Program Files
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
InfoBeforeFile=README-Windows-installer.txt

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; the PyInstaller onedir build (TabForge.exe, tabforge-cli.exe, _internal\, models\)
; data\ is deliberately NOT installed: without it TabForge runs in installed mode and keeps
; settings in %APPDATA%\TabForge and logs in %LOCALAPPDATA%\TabForge.
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "data\*,portable.flag"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\TabForge"; Filename: "{app}\TabForge.exe"; Comment: "TabForge {#AppVersion} - {#AppEdition}"
Name: "{group}\Uninstall TabForge"; Filename: "{uninstallexe}"
Name: "{autodesktop}\TabForge"; Filename: "{app}\TabForge.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\TabForge.exe"; Description: "{cm:LaunchProgram,TabForge}"; Flags: nowait postinstall skipifsilent
