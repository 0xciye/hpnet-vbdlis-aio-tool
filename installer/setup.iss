#ifndef AppVersion
  #error AppVersion is required
#endif
#ifndef AppVersionNumeric
  #error AppVersionNumeric is required
#endif
#ifndef AppSource
  #error AppSource is required
#endif
#ifndef OutputDir
  #error OutputDir is required
#endif
#ifndef OutputBaseFilename
  #error OutputBaseFilename is required
#endif
#ifndef AppIcon
  #error AppIcon is required
#endif

#define AppName "HPNet VBDLIS AIO Tool"
#define AppExe "HPNET & VBDLIS Tools.exe"

[Setup]
AppId={{A33865AA-1B0D-4505-8B18-3E15CC97D1AC}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=HPNet
AppPublisherURL=https://ciyetools.me
AppSupportURL=https://ciyetools.me/support
AppUpdatesURL=https://ciyetools.me/download
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseFilename}
SetupIconFile={#AppIcon}
VersionInfoVersion={#AppVersionNumeric}
VersionInfoCompany=HPNet
VersionInfoDescription=Bộ cài {#AppName}
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersionNumeric}
MinVersion=10.0.10240
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
WizardStyle=modern dynamic
ShowLanguageDialog=no
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes
CloseApplications=yes
RestartApplications=no
RestartIfNeededByRun=no
SetupLogging=yes
Compression=lzma2/ultra64
SolidCompression=yes

[Languages]
Name: "vietnamese"; MessagesFile: "compiler:Default.isl,{#SourcePath}\Vietnamese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
Source: "{#AppSource}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{group}\Gỡ cài đặt {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
function InitializeSetup(): Boolean;
begin
  Result := IsWin64 and (not IsArm64);
  if not Result then
    MsgBox('Phần mềm chỉ hỗ trợ Windows 10/11 64-bit (AMD64).', mbError, MB_OK);
end;
