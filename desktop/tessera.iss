; Inno Setup script for the Tessera Windows installer. Built by .github/workflows/desktop.yml:
;   iscc /DAppVersion=0.6.0 desktop\tessera.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6A0B4E2C-3F1D-4B7A-9C2E-7D5A1E9F4B30}
AppName=Tessera
AppVersion={#AppVersion}
AppVerName=Tessera {#AppVersion}
AppPublisher=Tessera (open source)
AppPublisherURL=https://alijaipuri.github.io/tessera/
AppSupportURL=https://github.com/alijaipuri/tessera/issues
AppUpdatesURL=https://github.com/alijaipuri/tessera/releases
DefaultDirName={localappdata}\Programs\Tessera
DefaultGroupName=Tessera
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Tessera-win-x64
SetupIconFile=tessera.ico
UninstallDisplayIcon={app}\Tessera.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\Tessera\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Tessera"; Filename: "{app}\Tessera.exe"
Name: "{autodesktop}\Tessera"; Filename: "{app}\Tessera.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Tessera.exe"; Description: "Open Tessera"; Flags: nowait postinstall skipifsilent

; Your data (models, settings, keys, trades) lives in %APPDATA%\Tessera and is kept on uninstall.
