; Spoty Downloader — установщик Inno Setup 6
; Сборка: ISCC.exe spotydownloader.iss  (результат в Output\)
; Тест без скачивания компонентов: Setup.exe /SILENT /SKIPDEPS /DIR="..."

#define MyAppName "Spoty Downloader"
#define MyAppVersion "5.2"
#define MyAppPublisher "sanchofay"
#define MyAppURL "https://github.com/sanchofay/spotydownloadertwo"
#define SrcDir "..\spotydownloader_v5.2"

[Setup]
AppId={{C5A9E2F4-7B1D-4E8A-9F3C-2D5E6A7B8C9D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\SpotyDownloader
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=SpotyDownloader-Setup-{#MyAppVersion}
SetupIconFile={#SrcDir}\app.ico
UninstallDisplayIcon={app}\app.ico
UninstallDisplayName={#MyAppName}
WizardStyle=modern
Compression=lzma2/ultra64
SolidCompression=yes
VersionInfoVersion=5.2.0.0
VersionInfoDescription={#MyAppName} — установщик
CloseApplications=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SrcDir}\spotify_dl_gui.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\install.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\run.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\app.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SrcDir}\fonts\*"; DestDir: "{app}\fonts"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\spotify_dl_gui.py"""; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; Comment: "Скачивание музыки из Spotify в .m4a"
Name: "{group}\Обновить компоненты"; Filename: "{app}\install.bat"; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; Comment: "Обновить spotDL и yt-dlp до свежих версий"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\spotify_dl_gui.py"""; WorkingDir: "{app}"; IconFilename: "{app}\app.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\install.bat"; Parameters: "--no-pause"; WorkingDir: "{app}"; StatusMsg: "Устанавливаю компоненты: Python, spotDL, yt-dlp, ffmpeg, Deno..."; Check: ShouldInstallDeps
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\spotify_dl_gui.py"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent; Check: RuntimeReady

[UninstallDelete]
; python\ и install.log появляются после установки — убираем всю папку программы целиком
Type: filesandordirs; Name: "{app}"

[Code]
function CmdLineParamExists(const Value: string): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Value) = 0 then
    begin
      Result := True;
      Exit;
    end;
end;

function ShouldInstallDeps: Boolean;
begin
  Result := not CmdLineParamExists('/SKIPDEPS');
end;

function RuntimeReady: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\python\python.exe'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and ShouldInstallDeps and not RuntimeReady then
    MsgBox('Компоненты не установились (возможно, нет интернета).' + #13#10 +
           'Запустите «Обновить компоненты» из меню «Пуск» или install.bat в папке программы.',
           mbInformation, MB_OK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if MsgBox('Удалить также настройки программы и скачанные компоненты (ffmpeg, Deno)?' + #13#10 +
              'Скачанная музыка останется на месте.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DelTree(ExpandConstant('{%USERPROFILE}\.spotify_dl_gui'), True, True, True);
      DelTree(ExpandConstant('{%USERPROFILE}\.spotdl'), True, True, True);
    end;
  end;
end;
