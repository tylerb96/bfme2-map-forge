; Inno Setup script: builds dist\BFME2MapForge-<version>-Setup.exe from the PyInstaller folder.
; packaging\build_exe.bat runs this automatically when Inno Setup 6 is installed
; (winget install JRSoftware.InnoSetup).
;
; The app was called "BFME2 Map Companion" up to 0.3; the AppId is unchanged, so this
; installer replaces that install (its folder, Start menu entry and desktop shortcut go)
; rather than adding a second app. Settings and read game data live elsewhere
; (%USERPROFILE%\.bfme2-companion, %LOCALAPPDATA%\BFME2MapCompanion) and are kept.
#define AppName "BFME2 Map Forge"
#define AppExe "BFME2MapForge.exe"
#define AppVersion "0.9.7.2"

[Setup]
AppId={{6C3E2B9A-6B0E-4F43-9E3D-BF2E2C0A7A51}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=BFME2 Map Forge
DefaultDirName={localappdata}\Programs\BFME2MapForge
UsePreviousAppDir=no
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=BFME2MapForge-{#AppVersion}-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2
SolidCompression=yes
DisableProgramGroupPage=yes
; Close a running copy of the app first: its files are in use and would not be
; replaced (an install over a running 0.4.0 left the old app in place).
CloseApplications=force
RestartApplications=no
; Tell Explorer to refresh its icons once installed: the exe's path never changes, so
; without this the desktop and Start menu kept showing an older version's icon from
; Windows' icon cache (seen after 0.9.6.1's new icon). It writes nothing itself.
ChangesAssociations=yes
WizardStyle=modern

[InstallDelete]
; The old name's install, if present.
Type: filesandordirs; Name: "{localappdata}\Programs\BFME2MapCompanion"
Type: filesandordirs; Name: "{userprograms}\BFME2 Map Companion"
Type: files; Name: "{userdesktop}\BFME2 Map Companion.lnk"
; An earlier version's shortcut icon (see [Icons]).
Type: files; Name: "{app}\icon-*.ico"

[Files]
Source: "..\dist\BFME2MapForge\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
; The shortcuts' icon, under a name that changes with every version (see [Icons]).
Source: "icon.ico"; DestDir: "{app}"; DestName: "icon-{#AppVersion}.ico"; Flags: ignoreversion

[Icons]
; Windows caches a shortcut's icon by the file it comes from. Taking it from a file
; named for this version means a new version's icon always shows; taking it from the
; exe (same path every version) kept an old icon on show after 0.9.6.1.
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\icon-{#AppVersion}.ico"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\icon-{#AppVersion}.ico"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
; A silent install is the app updating itself (updates.py): the installer has
; closed the running copy, so start the new one.
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: WizardSilent
