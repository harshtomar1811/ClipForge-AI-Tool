@echo off
rem ClipForge commands. Works in PowerShell and in Command Prompt:
rem   .\clipforge start
setlocal
if "%~1"=="" goto help
set "CF_SCRIPT=%~dp0scripts\%~1.ps1"
if /i "%~1"=="common" goto help
if not exist "%CF_SCRIPT%" goto help
set "CF_ARGS="
:next
shift /1
if "%~1"=="" goto run
set CF_ARGS=%CF_ARGS% %1
goto next
:run
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%CF_SCRIPT%" %CF_ARGS%
exit /b %ERRORLEVEL%
:help
echo Usage: .\clipforge COMMAND
echo.
echo   check             Look at this computer and list missing programs
echo   setup             Install packages and prepare the data folder (run once, and after updates)
echo   start             Start everything and open the page
echo   models            Download the AI models (about 14 GB)
echo   check-ai          Test the speech models on this computer
echo   evaluate          Compare speech models on the sentences you corrected
echo   check-clips       Test the search for clips with the language model
echo   evaluate-clips    Compare suggested clips with the moments you marked
echo   check-framing     Test the vertical frame on drawn people
echo   evaluate-framing  Measure the vertical frames of your own clips
echo   check-render      Test finished videos: size, sound, captions and speed
echo   test              Run all tests
echo   test-browser      Test the pages in Chromium and Firefox
echo   types             Update the TypeScript types after an API change
echo   update-links      Get the newest downloader when YouTube links stop working
echo   run               Run one backend tool, for example: .\clipforge run alembic history
exit /b 1
