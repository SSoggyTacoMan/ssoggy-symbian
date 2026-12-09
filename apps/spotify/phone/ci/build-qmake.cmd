@echo off
rem Build Symspot with qmake + sbs into a .sis (see shell\symspot.pro). Needs the toolchain from
rem apps\whatsapp\ci\fetch.ps1 + assemble-sdk.ps1 in C:\QtSDK. Qt for Symbian builds in-source only,
rem on the SDK's drive, so apps\spotify is copied to C:\build\spotify first (the relay is left out).
setlocal
set SRC=%~dp0..\..
set DST=C:\build\spotify
call C:\QtSDK\Symbian\SDKs\SymbianSR1Qt474\env.bat
if errorlevel 1 exit /b 1

if exist %DST% rmdir /s /q %DST%
xcopy /E /I /Q /Y "%SRC%\phone" %DST%\phone >nul
copy /Y "%SRC%\LICENSE" %DST%\ >nul
copy /Y "%SRC%\NOTICE.md" %DST%\ >nul
python %DST%\phone\tools\make_qrc.py
if errorlevel 1 exit /b 1
cd /d %DST%\phone\shell

echo === qmake symspot
qmake symspot.pro -spec symbian-sbsv2 CONFIG+=release
if errorlevel 1 exit /b 1

echo === sbs
call sbs -c arm.v5.urel.gcce4_4_1
if errorlevel 1 exit /b 1

echo === createpackage
call createpackage.bat symspot_template.pkg release-armv5
if errorlevel 1 exit /b 1

dir *.sis*
endlocal
