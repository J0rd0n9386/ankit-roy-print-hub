; Inno Setup Installer Script for Ankit Roy Print Agent
#define MyAppName "Ankit Roy Print Agent"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "Ankit Roy Print"
#define MyAppExeName "Ankit Roy Print Agent.exe"

[Setup]
AppId={{8D6D4A70-9F7E-4D6D-9C65-ANKITROYPRINT01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\AnkitRoyPrintAgent
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=AnkitRoyPrintAgentSetup-{#MyAppVersion}
SetupIconFile=..\agent\assets\logo.ico
LicenseFile=..\agent\assets\SUMATRAPDF_LICENSE.txt
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"; Flags: checkedonce
Name: "startup"; Description: "Launch automatically when Windows starts"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\Ankit Roy Print Agent.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\agent\assets\SUMATRAPDF_LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
