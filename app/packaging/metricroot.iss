; Inno Setup 6 script, run by build_windows.ps1:
;   ISCC /DAppVersion=0.1.0 /DSourceDir=<bundle> /DOutputDir=<out> metricroot.iss
; Installs per user by default, so no administrator rights are needed.

#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z
#endif
#ifndef SourceDir
  #error Pass /DSourceDir=path to the PyInstaller folder
#endif
#ifndef OutputDir
  #define OutputDir "."
#endif

[Setup]
AppId={{6F0B8B7E-2C55-4C0B-9E6D-1B8F4B9C3A21}
AppName=Metricroot
AppVersion={#AppVersion}
AppPublisher=Metricroot
DefaultDirName={autopf}\Metricroot
DefaultGroupName=Metricroot
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename=Metricroot-{#AppVersion}-windows-x64-setup
UninstallDisplayIcon={app}\Metricroot.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Metricroot"; Filename: "{app}\Metricroot.exe"
Name: "{autodesktop}\Metricroot"; Filename: "{app}\Metricroot.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Run]
Filename: "{app}\Metricroot.exe"; Description: "{cm:LaunchProgram,Metricroot}"; Flags: nowait postinstall skipifsilent
