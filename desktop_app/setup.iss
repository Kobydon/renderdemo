; Inno Setup script - makes Output\AssempaFie-Graphics-Setup.exe
; (build_setup.bat runs this for you)

#define AppName "AssempaFie Graphics"
#define AppVersion "1.0"
#define AppExe "AssempaFie Graphics.exe"

[Setup]
AppId={{6F3B2C1A-8E4D-4B7A-9C21-A55E0F1D7B42}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=AssempaFie Graphics (developed by Kevin)
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; installs without asking for an administrator password (per-user), but lets an admin install for everyone
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename=AssempaFie-Graphics-Setup
SetupIconFile=assempa.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; close the running app when updating
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName} now"; Flags: nowait postinstall skipifsilent

; Note: the offline data (orders waiting to sync, saved sign-ins) is kept in
; %APPDATA%\AssempaFieGraphicsDesktop and is NOT removed on uninstall or update.
