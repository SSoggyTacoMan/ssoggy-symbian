#!/bin/sh
# run.sh's part inside the Ubuntu 18.04 container.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null
apt-get install -y -qq --no-install-recommends libqt4-dev libqt4-declarative libqt4-network libqt4-sql-sqlite \
    qt4-qmake g++ make python3 curl xvfb xauth fonts-dejavu-core >/dev/null 2>&1
app=/src/apps/magister

echo "== the app's C++"
cp -r $app/phone /tmp/app
(cd /tmp/app && qmake-qt4 Symmagister.pro >/dev/null && make -s QMAKE_CXXFLAGS+=-std=c++98 >/dev/null)
echo ok

echo "== attachment saver"
(cd $app/tools/qt4/saver && qmake-qt4 test.pro >/dev/null && make -s >/dev/null)
python3 $app/tools/qt4/saver/server.py >/dev/null 2>&1 &
server=$!
trap 'kill $server 2>/dev/null || true' EXIT
sleep 2
HOME=/tmp/saver-home $app/tools/qt4/saver/savertest 2>/tmp/saver.log

echo "== screens"
cd $app/tools/qt4
qmake-qt4 drive.pro >/dev/null && make -s >/dev/null
for _ in $(seq 180); do curl -sf http://127.0.0.1:8787/api/v1/health >/dev/null && break; sleep 1; done
sed 's|BASE|http://127.0.0.1:8787|' steps.txt > /tmp/steps
# never the real public relay
sed -i 's|relay = "[^"]*"|relay = "http://127.0.0.1:8788"|' $app/phone/qml/js/config.js
for _ in $(seq 60); do curl -sf http://127.0.0.1:8788/api/v1/health >/dev/null && break; sleep 1; done
mkdir -p /tmp/shots
HOME=/tmp/drive-home timeout 600 xvfb-run -a ./drive $app/phone/qml/main.qml /tmp/steps /tmp/shots
