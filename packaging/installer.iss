; iscc /DVersion=1.0.0 packaging\installer.iss
[Setup]
AppId={{6E0C5B1D-3C0B-4C39-9C52-2D7E1A5F8B61}
AppName=Melodix Wallpaper
AppVersion={#Version}
AppPublisher=Sk1ttels
AppPublisherURL=https://github.com/Sk1ttels/Melodix-Wallpaper
DefaultDirName={autopf}\MelodixWallpaper
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SourceDir=..
OutputDir=release
OutputBaseFilename=MelodixWallpaper-Windows-Setup
SetupIconFile=packaging\icon.ico
UninstallDisplayIcon={app}\MelodixWallpaper.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Files]
Source: "dist\MelodixWallpaper\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Melodix Wallpaper"; Filename: "{app}\MelodixWallpaper.exe"

[Run]
Filename: "{app}\MelodixWallpaper.exe"; Description: "{cm:LaunchProgram,Melodix Wallpaper}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\MelodixWallpaper.exe"; Parameters: "--quit"; RunOnceId: "Quit"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "MelodixWallpaper"; Flags: uninsdeletevalue
