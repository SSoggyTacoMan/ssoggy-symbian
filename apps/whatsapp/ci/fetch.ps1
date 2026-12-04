# Download the Symbian toolchain pieces from the Internet Archive and verify them.
# Nothing downloaded here is committed or republished by this repository.
$ErrorActionPreference = 'Stop'
$dl = 'D:\dl'
New-Item -ItemType Directory -Force -Path $dl | Out-Null

$files = @(
    @{ Name = 'QtSdk-offline-win-x86-v1.2.1.exe'
       Url  = 'https://archive.org/download/nokia_sdks_n_dev_tools2/QtSdk-offline-win-x86-v1.2.1.exe'
       Md5  = 'ef3c33cb8c5aa3104a83cec592da8cc1' },
    @{ Name = 'Belle_SDK_for_QtSDK_v1.2.1_SymbianSR1Qt474.7z'
       Url  = 'https://archive.org/download/nokia_sdks_n_dev_tools/Belle_SDK_for_QtSDK_v1.2.1_SymbianSR1Qt474.7z'
       Md5  = 'da6e98f33048668c460d6d75af884984' }
)

foreach ($f in $files) {
    $path = Join-Path $dl $f.Name
    $ok = (Test-Path $path) -and ((Get-FileHash $path -Algorithm MD5).Hash.ToLower() -eq $f.Md5)
    if (-not $ok) {
        Write-Host "Downloading $($f.Name)"
        & curl.exe -L --fail --retry 5 --retry-delay 10 --silent --show-error -o $path $f.Url
        if ($LASTEXITCODE -ne 0) { throw "download failed: $($f.Name)" }
        $hash = (Get-FileHash $path -Algorithm MD5).Hash.ToLower()
        if ($hash -ne $f.Md5) { throw "MD5 mismatch for $($f.Name): $hash" }
    }
    Write-Host "OK $($f.Name) $((Get-Item $path).Length) bytes"
}
