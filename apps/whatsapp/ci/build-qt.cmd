@echo off
rem Build one Qt project under client\ into a .sis with the Belle (Qt 4.7.4) target.
rem   usage: build-qt.cmd <folder under client\> <project name without .pro> [package version]
rem The package version (e.g. 1.1.64, CI's build counter last) replaces the .pro's VERSION: qmake's
rem -after applies it once the .pro has been read, and the generated .pkg header carries it.
rem Qt for Symbian builds in-source only and the project must be on the same drive as the SDK (C:).
setlocal
set SRC=%~dp0..\client\%1
set NAME=%2
set DST=C:\build\%1
set AFTER=
if not "%3"=="" set AFTER=-after VERSION=%3
call C:\QtSDK\Symbian\SDKs\SymbianSR1Qt474\env.bat
if errorlevel 1 exit /b 1

if exist %DST% rmdir /s /q %DST%
xcopy /E /I /Q /Y "%SRC%" %DST% >nul
cd /d %DST%

echo === qmake %NAME%
qmake %NAME%.pro -spec symbian-sbsv2 CONFIG+=release %AFTER%
if errorlevel 1 exit /b 1

echo === sbs
call sbs -c arm.v5.urel.gcce4_4_1
if errorlevel 1 exit /b 1

echo === createpackage
call createpackage.bat %NAME%_template.pkg release-armv5
if errorlevel 1 exit /b 1

dir *.sis*
endlocal
