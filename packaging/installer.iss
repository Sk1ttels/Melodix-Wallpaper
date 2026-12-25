; iscc /DVersion=1.0.0 packaging\installer.iss
[Setup]
AppId={{6E0C5B1D-3C0B-4C39-9C52-2D7E1A5F8B61}
AppName=Spotify Wallpaper
AppVersion={#Version}
AppPublisher=Sk1ttels
AppPublisherURL=https://github.com/Sk1ttels/SpotifyWallpaper
DefaultDirName={autopf}\SpotifyWallpaper
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SourceDir=..
OutputDir=release
OutputBaseFilename=SpotifyWallpaper-Windows-Setup
SetupIconFile=packaging\icon.ico
UninstallDisplayIcon={app}\SpotifyWallpaper.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Files]
Source: "dist\SpotifyWallpaper\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Spotify Wallpaper"; Filename: "{app}\SpotifyWallpaper.exe"

[Run]
Filename: "{app}\SpotifyWallpaper.exe"; Description: "{cm:LaunchProgram,Spotify Wallpaper}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\SpotifyWallpaper.exe"; Parameters: "--quit"; RunOnceId: "Quit"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "SpotifyWallpaper"; Flags: uninsdeletevalue
