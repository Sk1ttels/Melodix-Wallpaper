Set WshShell = CreateObject("WScript.Shell")
WshShell.Run "powershell -NoProfile -WindowStyle Hidden -Command ""Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*desktop_wallpaper.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }""", 0, True
