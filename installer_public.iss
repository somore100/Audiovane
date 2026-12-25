; =====================================================
;  Audiovane - PUBLIC INSTALLER v1.0
;  by domore100
;  Fully self-contained - no Python needed by user
; =====================================================

#define AppName      "Audiovane"
#define AppShortName "Local TTS"
#define AppVersion   "1.4.0"
#define AppPublisher "domore100"
#define AppExeName   "Audiovane.exe"
#define AppURL       "https://github.com/somore100/audiovane"

[Setup]
AppId={{D4E2A1B3-7F6C-4A8D-9E0B-2C5F8A3D1E7F}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
DefaultDirName={autopf}\Audiovane
DefaultGroupName={#AppName}
AllowNoIcons=yes
OutputDir=setup_output
OutputBaseFilename=Audiovane_Setup_v{#AppVersion}
SetupIconFile=logo.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
WizardResizable=no
LicenseFile=LICENSE.txt
MinVersion=10.0
PrivilegesRequired=admin
UninstallDisplayIcon={app}\logo.ico
UninstallDisplayName={#AppName} {#AppVersion}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create desktop shortcut (named ""Local TTS"")"; GroupDescription: "Shortcuts:"
Name: "startmenu"; Description: "Add to Start Menu"; GroupDescription: "Shortcuts:"

[Files]
; Main application. AI models are not installed here: the app downloads them itself
; (Models & Setup) into the user's own folders, and shows each model's license first.
Source: "dist\Audiovane\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "logo.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\logo.ico"; Tasks: startmenu
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{commondesktop}\{#AppShortName}"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\logo.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName} now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Messages]
WelcomeLabel1=Welcome to Audiovane
WelcomeLabel2=Version {#AppVersion} by {#AppPublisher}%n%nFully offline text-to-speech and speech-to-text.%n%n  Supports Slovenian, English, Russian and more%n  No Python installation required%n  English voices (VCTK) + multilingual XTTS-v2%n  Offline speech recognition via Whisper%n%nAI models are downloaded inside the app afterwards (Models & Setup).%nThey need internet and a few GB of free disk space.%n%nClick Next to continue.
FinishedLabel=Audiovane has been installed!%n%nDesktop shortcut "Local TTS" has been created.%n%nClick Finish to close.

[Code]
