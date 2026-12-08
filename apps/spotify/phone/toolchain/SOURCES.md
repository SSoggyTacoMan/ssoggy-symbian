# Toolchain sources

CI downloads these archives at build time; they are **not** part of this repository.
Each one is checked against the SHA-1 and size in `manifest.json` before use.

| Archive | Contents | Source | Licence notes |
|---|---|---|---|
| `Belle_SDK_for_QtSDK_v1.2.1_SymbianSR1Qt474.7z` (84 MB) | The Qt SDK 1.2.1 "Symbian Belle" target: Qt 4.7.4 headers, libraries and host tools (`qmake`, `moc`, `rcc`), and the `epoc32` tree (headers, import libraries, `elf2e32`, `rcomp`, `makesis`, `signsis`, `mifconv`). | [Internet Archive: Nokia and Symbian SDKs and Dev tools](https://archive.org/details/nokia_sdks_n_dev_tools) | Nokia SDK licence (not redistributable by this repo); Qt parts are LGPL 2.1. Downloaded for personal use only. |
| `Gcce4.6.3.zip` (62 MB) | Sourcery CodeBench Lite 2012.03 `arm-none-symbianelf` GCC 4.6.3, for Windows (mingw32) and Linux. | same | GCC/binutils: GPL; Sourcery CodeBench Lite licence. |

The SDK archive also contains a leftover Raptor build log from 2014 (`epoc32/build/*.log`). `phone/tools/symbuild.py` copies its compiler, linker and `elf2e32` flags, so we don't need Raptor or Perl.

Signing uses Symspot's own self-signed certificate, `phone/signing/symspot.cer` (see the README there). Its private key is only in the `SYMSPOT_SIGN_KEY` Actions secret. Pull-request builds from forks, which can't read secrets, fall back to Qt's public test certificate in the SDK (`src/s60installs/selfsigned.cer/.key`, expired 2019). Reborn CFW installs self-signed packages.
