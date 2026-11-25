; Inno Setup script: builds dist\BFME2MapCompanion-Setup.exe from the PyInstaller folder.
; packaging\build_exe.bat runs this automatically when Inno Setup 6 is installed
; (winget install JRSoftware.InnoSetup).
#define AppName "BFME2 Map Companion"
#define AppVersion "0.3.0"

[Setup]
AppId={{6C3E2B9A-6B0E-4F43-9E3D-BF2E2C0A7A51}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\BFME2MapCompanion
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=BFME2MapCompanion-Setup
Compression=lzma2
SolidCompression=yes
DisableProgramGroupPage=yes

[Files]
Source: "..\dist\BFME2MapCompanion\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\BFME2MapCompanion.exe"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\BFME2MapCompanion.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Run]
Filename: "{app}\BFME2MapCompanion.exe"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
