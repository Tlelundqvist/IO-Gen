#define MyAppName "PLC Tool"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "PLC Tool"
#define MyAppExeName "PLCTool.exe"

[Setup]
AppId={{7C31C062-23D2-4E8D-9D10-5F4A43E807B1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\PLC Tool
DefaultGroupName=PLC Tool
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=PLC_Tool_Setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\PLC Tool"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\PLC Tool"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch PLC Tool"; Flags: nowait postinstall skipifsilent
