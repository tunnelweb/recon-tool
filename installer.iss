; inno setup script for recon tool.
; turns dist\RSeconTool.exe (built by build.bat) into a real windows
; installer, start menu shortcut, optional desktop icon, and an
; uninstaller that shows up in "add or remove programs".
;
; needs inno setup to compile: https://jrsoftware.org/isinfo.php
; free, and only on the machine building the installer. anyone just
; running the finished RSeconTool-Setup.exe doesnt need it.
;
; build.bat runs this itself via ISCC.exe if inno setup is installed.
; to do it by hand, open this in the inno setup compiler after running
; build.bat once, so dist\RSeconTool.exe actually exists.

#define MyAppName "Recon Tool"
#define MyAppVersion "1.0"
#define MyAppExeName "RSeconTool.exe"

[Setup]
AppId={{84C521A8-5BEB-4E12-A926-ADCEA74AFFFD}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=web
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=installer_output
OutputBaseFilename=RSeconTool-Setup
Compression=lzma2
SolidCompression=yes
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
WizardStyle=modern
; not code-signed, so smartscreen throws an "unknown publisher" warning
; the first time. thats just what happens without a paid certificate.
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
