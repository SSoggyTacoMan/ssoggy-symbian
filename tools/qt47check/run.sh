#!/bin/sh
# Type-check every app's phone C++ against the Qt 4.7.4 headers, the version on the N8. Desktop
# Qt 4.8 and 5 accept code that 4.7 refuses (QSslCertificate::subjectInfo gives a QString there),
# and only the Windows Symbian build would otherwise find it. Syntax and types only: nothing is
# linked, and code under Q_OS_SYMBIAN is not seen.
#
# Run in ubuntu:18.04 from the repository root:
#   docker run --rm -v "$PWD:/src" -w /src ubuntu:18.04 sh tools/qt47check/run.sh [app...]
# Apps: ao3 discord slack spotify store whatsapp press magister (default: all).
set -eu

if ! command -v g++ >/dev/null 2>&1 || ! command -v wget >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends g++ wget xz-utils zlib1g-dev ca-certificates >/dev/null
fi

# The headers of Ubuntu 11.10, which shipped Qt 4.7.4 and Qt Mobility 1.1. Hashes as in that
# release's package index.
qt=${QT47_DIR:-/tmp/qt47}
fetch() {  # path sha256
    name=${1##*/}
    wget -q -O "$qt/$name" "http://old-releases.ubuntu.com/ubuntu/pool/$1"
    echo "$2  $qt/$name" | sha256sum -c - >/dev/null
    (cd "$qt" && ar x "$name" && tar -xf data.tar.* && rm -f data.tar.* control.tar.* debian-binary)
}
if [ ! -f "$qt/done" ]; then
    mkdir -p "$qt"
    fetch main/q/qt4-x11/libqt4-dev_4.7.4-0ubuntu8.3_amd64.deb 202ecbb9c73a55b7a68901bb3f5caa7be27c1d2a2e07efcb30fe823230e248fd
    fetch universe/q/qtmobility/qtmobility-dev_1.1.0-0ubuntu4_amd64.deb d6cc088a08ea4f724fc59d272adf4f7bf9d9c729a4567c689fe21e118febefa1
    touch "$qt/done"
fi

inc="-isystem $qt/usr/include/qt4"
for m in QtCore QtGui QtNetwork QtDeclarative QtMultimedia; do inc="$inc -isystem $qt/usr/include/qt4/$m"; done
for m in QtMobility QtMultimediaKit QtFeedback QtSystemInfo; do inc="$inc -isystem $qt/usr/include/$m"; done

# The moc output a .cpp includes is not needed to check its types.
moc=$(mktemp -d)
trap 'rm -rf "$moc"' EXIT

apps=${*:-ao3 discord slack spotify store whatsapp press magister}
status=0
for app in $apps; do
    case $app in
        ao3)      root=apps/ao3/phone; srcs="$root/src/*.cpp"; own="-I$root/src" ;;
        discord)  root=apps/discord/phone; srcs="$root/main.cpp $root/native/*.cpp"
                  own="-I$root -I$root/native -I$root/3rdparty/mbedtls/include -I$root/3rdparty/qrcodegen" ;;
        slack)    root=apps/slack/phone; srcs="$root/main.cpp $root/native/*.cpp"
                  own="-I$root -I$root/native -I$root/3rdparty/mbedtls/include -I$root/3rdparty/qrcodegen" ;;
        spotify)  root=apps/spotify/phone/shell; srcs="$root/src/*.cpp"; own="-I$root/src" ;;
        store)    root=apps/store/phone; srcs="$root/src/*.cpp"; own="-I$root/src" ;;
        whatsapp) root=apps/whatsapp/client/app; srcs="$root/src/*.cpp"; own="-I$root/src" ;;
        press)    root=apps/press/phone; srcs="$root/src/*.cpp"; own="-I$root/src" ;;
        magister) root=apps/magister/phone; srcs="$root/src/*.cpp"; own="-I$root/src" ;;
        *) echo "unknown app $app"; exit 2 ;;
    esac
    echo "=== $app"
    for f in $(grep -ho '#include "[A-Za-z_]*\.moc"' $srcs | cut -d'"' -f2); do : > "$moc/$f"; done
    for f in $srcs; do
        # shellcheck disable=SC2086
        g++ -std=gnu++98 -fsyntax-only -fPIC -w $inc $own -I"$moc" "$f" || { echo "FAILED $f"; status=1; }
    done
done
[ $status -eq 0 ] && echo "qt47check: ok" || echo "qt47check: FAILED"
exit $status
