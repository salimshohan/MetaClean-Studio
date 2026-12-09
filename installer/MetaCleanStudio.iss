; Inno Setup Script for MetaClean Studio (Windows 11 64-bit)

[Setup]
AppId={{7E8B64D1-9F42-4B7A-9C30-4E7B6A21D910}
AppName=MetaClean Studio
AppVersion=1.0.0
AppPublisher=salimshohan
AppPublisherURL=https://github.com/salimshohan/MetaClean-Studio
DefaultDirName={autopf}\MetaClean Studio
DefaultGroupName=MetaClean Studio
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\output
OutputBaseFilename=MetaClean-Studio-v1.0.0-Windows-x64-Setup
SetupIconFile=..\app\resources\icons\metaclean_studio.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\MetaClean-Studio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\MetaClean Studio"; Filename: "{app}\MetaClean-Studio.exe"
Name: "{autodesktop}\MetaClean Studio"; Filename: "{app}\MetaClean-Studio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MetaClean-Studio.exe"; Description: "{cm:LaunchProgram,MetaClean Studio}"; Flags: nowait postinstall skipifsilent
