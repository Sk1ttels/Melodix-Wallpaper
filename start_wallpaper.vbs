Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "D:\SpotifyWallpaper"
WshShell.Run "cmd /c cd /d D:\SpotifyWallpaper && pythonw .\desktop_wallpaper.py", 0, False
