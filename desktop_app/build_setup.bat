@echo off
REM =====================================================================
REM  AssempaFie Graphics - build "AssempaFie-Graphics-Setup.exe"
REM
REM  Run this ONCE on ONE computer that has Python 3.7 and internet.
REM  The setup file it makes installs the app on any Windows PC -
REM  those PCs do NOT need Python or pip.
REM
REM  Needs (only on this build computer):
REM    1. Python 3.7 (you already have it)
REM    2. Inno Setup 6 (free): https://jrsoftware.org/isdl.php  - just install it
REM =====================================================================
cd /d "%~dp0"
setlocal

set PY=py -3.7
%PY% --version >nul 2>nul || set PY=py -3
%PY% --version >nul 2>nul || set PY=python

echo.
echo [1/3] Installing the build tool (PyInstaller) - only on this computer...
%PY% -m pip install --upgrade "pyinstaller==5.13.2"
if errorlevel 1 goto :fail

echo.
echo [2/3] Packing the app into "AssempaFie Graphics.exe"...
if exist build rmdir /s /q build
if exist "dist\AssempaFie Graphics" rmdir /s /q "dist\AssempaFie Graphics"
%PY% -m PyInstaller --noconfirm --clean --windowed --onedir ^
  --name "AssempaFie Graphics" ^
  --icon assempa.ico ^
  --add-data "asempa.jpg;." ^
  --add-data "asempa_small.png;." ^
  --add-data "assempa.ico;." ^
  --add-data "qrcode_app.png;." ^
  --add-data "call.html;." ^
  main.py
if errorlevel 1 goto :fail

echo.
echo [3/3] Making the setup file...
set ISCC=
REM look for Inno Setup (any version, any install place)
for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do if not defined ISCC set ISCC="%%I"
for /d %%D in ("%ProgramFiles(x86)%\Inno Setup*" "%ProgramFiles%\Inno Setup*" "%LocalAppData%\Programs\Inno Setup*" "C:\Inno Setup*") do if not defined ISCC if exist "%%~D\ISCC.exe" set ISCC="%%~D\ISCC.exe"
for %%V in (6 7) do for %%K in ("HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup %%V_is1" "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup %%V_is1" "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup %%V_is1") do if not defined ISCC for /f "tokens=2,*" %%A in ('reg query %%K /v InstallLocation 2^>nul ^| find "InstallLocation"') do if exist "%%BISCC.exe" set ISCC="%%BISCC.exe"
if not defined ISCC (
  echo.
  echo  Inno Setup was not found, so only the app folder was made:
  echo     dist\AssempaFie Graphics\AssempaFie Graphics.exe
  echo  That folder already runs on any PC without Python - you can copy it.
  echo  To make the setup file: open Inno Setup, File - Open - setup.iss,
  echo  then press Ctrl+F9. The setup file appears in the Output folder.
  goto :end
)
%ISCC% setup.iss
if errorlevel 1 goto :fail

echo.
echo =====================================================================
echo  DONE:  Output\AssempaFie-Graphics-Setup.exe
echo  Copy that one file to each computer and double-click it to install.
echo =====================================================================
explorer Output
goto :end

:fail
echo.
echo  Something went wrong - read the messages above.
:end
pause
