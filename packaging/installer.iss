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
#define AppVersion "0.9.9.10"
; The game engine view's engine (packaging\engine_archive.py writes it): EngineId, EngineHash, EngineUrl,
; EngineZip, EngineZipHash, EngineZipSize. Without it the installer has no engine choice.
#if FileExists(AddBackslash(SourcePath) + "..\dist\engine.iss")
  #include "..\dist\engine.iss"
#endif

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
#ifdef EngineId
; The engine arrives as a .zip (downloaded, checked by its SHA-256, then unpacked).
ArchiveExtraction=full
#endif

#ifdef EngineId
[Types]
Name: "full"; Description: "Map Forge with the game engine view"
Name: "compact"; Description: "Map Forge only"
Name: "custom"; Description: "Choose"; Flags: iscustom

[Components]
Name: "main"; Description: "BFME2 Map Forge"; Types: full compact custom; Flags: fixed
; Optional: pictures of a map as the game's own engine draws it (OpenBFME on Godot), from the game files
; on the player's PC. Its own download, fetched only when it isn't installed already at this version;
; updates keep the choice made the last time.
Name: "engine"; Description: "Game engine view (OpenBFME): a {#Int(EngineZipSize) / 1000000} MB download when not already installed"; Types: full; ExtraDiskSpaceRequired: 220000000
#endif

[InstallDelete]
#ifdef EngineId
; An engine left unticked, or an older one, goes (a current one stays: nothing is downloaded again).
Type: filesandordirs; Name: "{app}\engine"; Check: EngineGoes
#endif
; The old name's install, if present.
Type: filesandordirs; Name: "{localappdata}\Programs\BFME2MapCompanion"
Type: filesandordirs; Name: "{userprograms}\BFME2 Map Companion"
Type: files; Name: "{userdesktop}\BFME2 Map Companion.lnk"
; An earlier version's shortcut icon (see [Icons]).
Type: files; Name: "{app}\icon-*.ico"

[Files]
Source: "..\dist\BFME2MapForge\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
; Map Forge's licence and who made what it is built on (bfme2-map-studio, OpenBFME, Godot, three.js...)
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\CREDITS.md"; DestDir: "{app}"; Flags: ignoreversion
#ifdef EngineId
Source: "{#EngineUrl}"; DestName: "{#EngineZip}"; DestDir: "{app}\engine"; ExternalSize: {#EngineZipSize}; \
  Hash: "{#EngineZipHash}"; Components: engine; Check: EngineNeeded; \
  Flags: external download extractarchive recursesubdirs createallsubdirs ignoreversion
#endif
; The shortcuts' icon, under a name that changes with every version (see [Icons]).
Source: "icon.ico"; DestDir: "{app}"; DestName: "icon-{#AppVersion}.ico"; Flags: ignoreversion

[UninstallDelete]
; The game engine view's working folder: the engine's prepared projects and the game files it reads (hard
; links to the game's own files where they share a drive - removing a link leaves the game's file as it is -
; else copies). Maps, saved maps and settings stay, as before.
Type: filesandordirs; Name: "{localappdata}\BFME2MapCompanion\workshop\local\openbfme"
; The engine Map Forge itself downloaded ("Get the game engine view" in the app: src/companion/engine_install.py),
; and what an interrupted download left. Only Map Forge uses it; the game never reads it.
Type: filesandordirs; Name: "{localappdata}\BFME2MapCompanion\engine"
Type: filesandordirs; Name: "{localappdata}\BFME2MapCompanion\engine.new"
Type: filesandordirs; Name: "{localappdata}\BFME2MapCompanion\engine.old"
Type: filesandordirs; Name: "{localappdata}\BFME2MapCompanion\engine-download"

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
#ifdef EngineId

[Code]
// The engine already installed at this version: its runtime.json (the manifest of every engine file) is
// the one this installer names.
function EngineCurrent: Boolean;
var
  Manifest: String;
begin
  Manifest := ExpandConstant('{app}\engine\runtime.json');
  Result := FileExists(Manifest) and (CompareText(GetSHA256OfFile(Manifest), '{#EngineHash}') = 0);
end;

function EngineNeeded: Boolean;
begin
  Result := not EngineCurrent;
end;

function EngineGoes: Boolean;
begin
  Result := (not WizardIsComponentSelected('engine')) or (not EngineCurrent);
end;

// A silent install is the app updating itself (updates.py). Updating an install made before the engine was a
// choice (no choice saved in its uninstall entry, only read here) leaves the engine out: a player adds it by
// running the installer themselves. Later updates keep whatever was chosen.
procedure InitializeWizard;
begin
  if WizardSilent and not RegValueExists(HKCU,
      'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6C3E2B9A-6B0E-4F43-9E3D-BF2E2C0A7A51}_is1',
      'Inno Setup: Selected Components') then
    WizardSelectComponents('!engine');
end;
#endif
