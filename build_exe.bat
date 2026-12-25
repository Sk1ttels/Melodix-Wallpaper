@echo off
chcp 65001 >nul
echo Встановлення залежностей та збірка SpotifyWallpaper.exe...
pip install -r requirements.txt pyinstaller
pyinstaller --noconsole --onefile --name "SpotifyWallpaper" --add-data "index.html;." desktop_wallpaper.py
echo.
echo Готово! Автономний файл знаходиться у папці dist\SpotifyWallpaper.exe
pause
