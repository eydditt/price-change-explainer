#define MyAppName "Price Change Explainer"
#define MyAppVersion "1.0.1"
#define MyAppPublisher "Price Change Explainer Project"
#define MyAppExeName "PriceChangeExplainer.exe"

[Setup]
AppId={{A17A7C7A-7E9B-4E70-91A3-1F72F0B29E12}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\PriceChangeExplainer
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=output
OutputBaseFilename=PriceChangeExplainer-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\PriceChangeExplainer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
var
  RemoveUserData: Boolean;

function InitializeUninstall(): Boolean;
begin
  RemoveUserData := (MsgBox('Also remove your settings and generated reports? Choose No to keep them.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES);
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  AppDataDir, LocalDataDir: String;
begin
  if (CurUninstallStep = usPostUninstall) and RemoveUserData then
  begin
    AppDataDir := ExpandConstant('{userappdata}\PriceChangeExplainer');
    LocalDataDir := ExpandConstant('{localappdata}\PriceChangeExplainer');
    if DirExists(AppDataDir) then DelTree(AppDataDir, True, True, True);
    if DirExists(LocalDataDir) then DelTree(LocalDataDir, True, True, True);
  end;
end;
