@echo off
setlocal
cd /d "%~dp0"
echo Building DramaShorts Studio portable Windows folder...
py -3.11 -m pip install --upgrade pip
if errorlevel 1 goto error
py -3.11 -m pip install -r requirements.txt
if errorlevel 1 goto error
py -3.11 -c "import imageio_ffmpeg,shutil; shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), 'ffmpeg.exe')"
if errorlevel 1 goto error
py -3.11 -m PyInstaller --noconfirm --clean --windowed --onedir --name DramaShortsStudio --add-binary "ffmpeg.exe;." --collect-all cv2 --collect-all PySide6 main.py
if errorlevel 1 goto error
echo.
echo Build complete: dist\DramaShortsStudio\DramaShortsStudio.exe
pause
exit /b 0
:error
echo Build failed. Review the error above.
pause
exit /b 1
