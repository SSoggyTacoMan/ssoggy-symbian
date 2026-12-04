@echo off
rem Build client\probe into a .sis with the Belle (Qt 4.7.4) target.
rem Qt for Symbian builds in-source only and the project must be on the same drive as the SDK (C:).
setlocal
call C:\QtSDK\Symbian\SDKs\SymbianSR1Qt474\env.bat
if errorlevel 1 exit /b 1

xcopy /E /I /Q /Y "%~dp0..\client\probe" C:\build\probe >nul
cd /d C:\build\probe

echo === tool versions
where qmake perl sbs arm-none-symbianelf-g++
arm-none-symbianelf-g++ --version

echo === qmake
qmake BelleProbe.pro -spec symbian-sbsv2 CONFIG+=release
if errorlevel 1 exit /b 1

echo === sbs
call sbs -c arm.v5.urel.gcce4_4_1
if errorlevel 1 exit /b 1

echo === createpackage
call createpackage.bat BelleProbe_template.pkg release-armv5
if errorlevel 1 exit /b 1

dir *.sis*
endlocal
