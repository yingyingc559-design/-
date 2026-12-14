#ifndef AtlasVersion
#error Supply AtlasVersion
#endif
[Setup]
AppId={{CB70F3AC-76F9-4095-886F-0C96AE63F528}
AppName=Research Atlas
AppVersion={#AtlasVersion}
AppPublisher=Research Atlas
DefaultDirName={localappdata}\Programs\ResearchAtlas
DefaultGroupName=Research Atlas
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableDirPage=no
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
OutputDir=..\release
OutputBaseFilename=ResearchAtlas-Setup
SetupIconFile=atlas.ico
UninstallDisplayIcon={app}\ResearchAtlas.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
[Languages]
Name: "zhcn"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked
[Files]
Source: "..\dist\ResearchAtlas\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\Research Atlas"; Filename: "{app}\ResearchAtlas.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\Research Atlas"; Filename: "{app}\ResearchAtlas.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\ResearchAtlas.exe"; Description: "{cm:LaunchProgram,Research Atlas}"; Flags: nowait postinstall skipifsilent
[Code]
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Target, LibraryPath: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then begin
    Target := AddBackslash(Lowercase(ExpandFileName(WizardDirValue)));
    LibraryPath := AddBackslash(Lowercase(ExpandConstant('{localappdata}\ResearchAtlas')));
    if (Pos(LibraryPath, Target) = 1) or FileExists(Target + 'atlas.sqlite3') or FileExists(Target + 'portable.flag') then begin
      MsgBox('请选择独立的程序目录。请勿安装到资料库或便携版目录。', mbError, MB_OK);
      Result := False;
    end;
  end;
end;
