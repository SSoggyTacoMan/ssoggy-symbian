@echo off
rem Build Symstore (apps\store\phone) into a .sis with the Belle (Qt 4.7.4) target.
rem   usage: build-qt.cmd [package version [bundle folder]]   (the SDK is assembled first by apps\whatsapp\ci\assemble-sdk.ps1)
rem With a bundle folder (forward slashes, e.g. C:/build/bundle: catalog.json, catalog.json.sig and the app .sis files)
rem the package also carries them: that is Symstore-full.sis (see store-bundle.yml, phone/src/bundle.cpp).
rem BUNDLE_DIR comes before -after: everything after -after is assigned only once the .pro has been read.
rem The package version (e.g. 1.0.12, CI's build counter last) replaces the .pro's VERSION through qmake's -after.
rem Same recipe as apps\whatsapp\ci\build-qt.cmd: Qt for Symbian builds in-source only, and the
rem project must be on the same drive as the SDK (C:).
setlocal
set SRC=%~dp0..\phone
set NAME=Symstore
set DST=C:\build\store
set AFTER=
set BUNDLE=
if not "%1"=="" set AFTER=-after VERSION=%1
if not "%2"=="" set BUNDLE=BUNDLE_DIR=%2
call C:\QtSDK\Symbian\SDKs\SymbianSR1Qt474\env.bat
if errorlevel 1 exit /b 1

if exist %DST% rmdir /s /q %DST%
xcopy /E /I /Q /Y "%SRC%" %DST% >nul
cd /d %DST%

echo === qmake %NAME%
qmake %NAME%.pro -spec symbian-sbsv2 CONFIG+=release %BUNDLE% %AFTER%
if errorlevel 1 exit /b 1

echo === sbs
call sbs -c arm.v5.urel.gcce4_4_1
if errorlevel 1 exit /b 1

echo === createpackage
call createpackage.bat %NAME%_template.pkg release-armv5
if errorlevel 1 exit /b 1

dir *.sis*
endlocal
