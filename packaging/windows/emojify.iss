; Inno Setup script for the Windows installer (per user, no administrator rights).
; Built by .github/workflows/build.yml after PyInstaller: iscc /DAppVersion=x.y.z emojify.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{D1552726-2BBC-4F3D-B8C4-C20F93FF48DF}
AppName=Emojify
AppVersion={#AppVersion}
AppPublisher=Amariles
AppPublisherURL=https://github.com/Amariless/Emojify
DefaultDirName={localappdata}\Programs\Emojify
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=Emojify-{#AppVersion}-windows-setup
SetupIconFile=emojify.ico
UninstallDisplayIcon={app}\Emojify.exe
UninstallDisplayName=Emojify
LicenseFile=..\..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[Files]
Source: "..\..\dist\Emojify\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\..\THIRD-PARTY-NOTICES.md"; DestDir: "{app}"; DestName: "THIRD-PARTY-NOTICES.txt"; Flags: ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{userprograms}\Emojify"; Filename: "{app}\Emojify.exe"

[Run]
Filename: "{app}\Emojify.exe"; Parameters: "--setup"; Flags: runhidden waituntilterminated
Filename: "{app}\Emojify.exe"; Description: "{cm:LaunchProgram,Emojify}"; Flags: nowait postinstall

[UninstallRun]
Filename: "{app}\Emojify.exe"; Parameters: "--unsetup"; Flags: runhidden waituntilterminated; RunOnceId: "unsetup"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  { Close the running instance so its files can be replaced }
  if FileExists(ExpandConstant('{app}\Emojify.exe')) then
  begin
    Exec(ExpandConstant('{app}\Emojify.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(1500);
  end;
  Result := '';
end;
