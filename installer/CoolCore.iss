; CoolCore installer (Inno Setup 6).  Build:  ISCC installer\CoolCore.iss
; Per-user install: no administrator rights, no autostart, no extra software, no downloads.

#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif

[Setup]
AppId={{6B1C7E3A-2F4D-4C8E-9A51-C0C0C0DE2026}
AppName=CoolCore
AppVersion={#AppVersion}
AppVerName=CoolCore {#AppVersion}
AppPublisher=Artful Images
AppCopyright=Copyright (c) Artful Images
VersionInfoVersion={#AppVersion}.0
VersionInfoCompany=Artful Images
VersionInfoDescription=CoolCore Setup - Intelligent PC Performance & Cooling Manager
VersionInfoProductName=CoolCore
DefaultDirName={autopf}\CoolCore
DefaultGroupName=CoolCore
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.16299
OutputDir=..\dist\installer
OutputBaseFilename=CoolCore_Setup
SetupIconFile=..\coolcore\assets\coolcore.ico
UninstallDisplayIcon={app}\CoolCore.exe
UninstallDisplayName=CoolCore
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
AppMutex=CoolCoreAppMutex
CloseApplications=yes
RestartApplications=no
InfoBeforeFile=..\installer\SAFETY.txt
LicenseFile=..\installer\LICENSE.txt
ChangesAssociations=no
ChangesEnvironment=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\CoolCore\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\CoolCore"; Filename: "{app}\CoolCore.exe"; Comment: "Intelligent PC Performance & Cooling Manager"
Name: "{autodesktop}\CoolCore"; Filename: "{app}\CoolCore.exe"; Tasks: desktopicon; Comment: "Intelligent PC Performance & Cooling Manager"

[Run]
Filename: "{app}\CoolCore.exe"; Description: "Open CoolCore now (starts in Safe Test Mode)"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Restore every change CoolCore made and remove its own autostart entry (if enabled) before files are removed.
Filename: "{app}\CoolCore.exe"; Parameters: "--uninstall-cleanup"; Flags: runhidden waituntilterminated; RunOnceId: "CoolCoreRestore"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
  begin
    if MsgBox('Also delete CoolCore''s settings, performance history and logs?' + #13#10 +
              '(Folder: ' + ExpandConstant('{localappdata}\CoolCore') + ')',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{localappdata}\CoolCore'), True, True, True);
  end;
end;
