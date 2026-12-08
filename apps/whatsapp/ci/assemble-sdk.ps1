# Assemble a minimal Qt SDK 1.2.1 Symbian Belle toolchain in C:\QtSDK without the GUI installer.
#
# - SDK target: the "SymbianSR1Qt474" instance (Qt 4.7.4 for Belle) from the Belle add-on archive.
# - Tools: only the Symbian\tools\* payloads (GCCE 4.4.1, Perl, SBS, 7za, helpers) carved out of
#   the Qt SDK 1.2.1 offline installer by carve7z.py.
# The instance's qt.conf / .qmake.cache hardcode C:/QtSDK, so that's where it goes.
$ErrorActionPreference = 'Stop'
$root   = 'C:\QtSDK'
$carved = 'D:\carved'

python -I (Join-Path $PSScriptRoot 'carve7z.py') D:\dl\QtSdk-offline-win-x86-v1.2.1.exe $carved
if ($LASTEXITCODE -ne 0) { throw 'carve failed' }

$picked = 0
foreach ($a in Get-ChildItem "$carved\*.7z") {
    $paths = & 7z l -ba -slt $a.FullName | Where-Object { $_ -like 'Path = *' } | ForEach-Object { $_.Substring(7) }
    if ($paths | Where-Object { $_ -like 'Symbian\tools\*' }) {
        Write-Host "tools payload: $($a.Name) ($([math]::Round($a.Length / 1MB, 1)) MB)"
        & 7z x -y -bso0 -bsp0 $a.FullName "-o$root"
        if ($LASTEXITCODE -ne 0) { throw "extract failed: $($a.Name)" }
        $picked++
    }
}
if ($picked -lt 4) { throw "expected >= 4 tools payloads (gcce4, perl, tools, sbs), got $picked" }

& 7z x -y -bso0 -bsp0 D:\dl\Belle_SDK_for_QtSDK_v1.2.1_SymbianSR1Qt474.7z "-o$root\Symbian\SDKs"
if ($LASTEXITCODE -ne 0) { throw 'Belle SDK extract failed' }

Remove-Item -Recurse -Force $carved
foreach ($p in 'Symbian\tools\gcce4\bin', 'Symbian\tools\perl\bin', 'Symbian\tools\sbs\bin',
               'Symbian\SDKs\SymbianSR1Qt474\bin\qmake.exe', 'Symbian\SDKs\SymbianSR1Qt474\env.bat') {
    if (-not (Test-Path (Join-Path $root $p))) { throw "missing after assembly: $p" }
    Write-Host "ok $p"
}
