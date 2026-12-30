@echo off
setlocal EnableExtensions
if exist "%~dp0ffmpeg\ffmpeg.exe" set "PATH=%~dp0ffmpeg;%PATH%"
cd /d "%~dp0tmp" || exit /b 2
where ffmpeg.exe >nul 2>&1
if errorlevel 1 (
  echo FFmpeg not found. Check PATH or the ffmpeg folder in the installation.
  exit /b 3
)
py -3.10 -B whisper_server.py
exit /b %errorlevel%
