@echo off
setlocal EnableExtensions
set "BASE=%SystemDrive%\whispercpp"
set "WORK=%BASE%\tmp"
if not exist "%~dp0VERSION" goto incomplete
for %%F in (start_whisper_server.bat whisper_main.ahk gpu_test_client.py dictation.py punct_zh_light.py taiwan_text.py whisper_server.py) do (
  if not exist "%~dp0%%F" goto incomplete
  if exist "%BASE%\%%F" goto existing
  if exist "%WORK%\%%F" goto existing
)
py -3.10 -B "%~dp0taiwan_text.py" || goto missing_opencc
if not exist "%WORK%\" mkdir "%WORK%" || goto failed
for %%F in (start_whisper_server.bat whisper_main.ahk) do (
  copy /-y "%~dp0%%F" "%BASE%\%%F" >nul || goto failed
)
for %%F in (gpu_test_client.py dictation.py punct_zh_light.py taiwan_text.py whisper_server.py) do (
  copy /-y "%~dp0%%F" "%WORK%\%%F" >nul || goto failed
)
echo Installed in "%BASE%". No service or microphone was started.
echo Start start_whisper_server.bat and wait for READY, then run whisper_main.ahk.
exit /b 0
:existing
echo Existing installation detected. No changes made. Follow the upgrade steps in README.md.
exit /b 2
:incomplete
echo Missing files. Extract the entire release archive first.
exit /b 3
:failed
echo Installation incomplete. Check folder permissions and files already copied.
exit /b 4
:missing_opencc
echo OpenCC test failed. Check Python 3.10 and run py -3.10 -m pip install opencc==1.4.2
exit /b 5
