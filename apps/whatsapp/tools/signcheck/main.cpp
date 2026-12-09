// Prints the X-Belle-* headers relay.cpp would put on a request, for tools/signcheck/run.sh to check
// against the relay's verifier (relay/belle_relay/signing.py). Desktop Qt 4.8, same source as the phone.
#include "relay.h"

#include <QCoreApplication>
#include <QFile>
#include <QNetworkRequest>
#include <QTextStream>
#include <QUrl>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    if (argc == 5 && QByteArray(argv[1]) == "time") {
        // time key relayTime nonce: the proof /health's time_sig must match (Config::acceptRelayTime)
        QTextStream(stdout) << "TimeProof: " << Config::timeProof(QByteArray(argv[2]), QByteArray(argv[3]).toLongLong(),
                                                                  QByteArray(argv[4])) << "\n";
        return 0;
    }
    if (argc < 5)
        return 2;
    // method url key bodyfile
    QNetworkRequest req(QUrl::fromEncoded(QByteArray(argv[2])));
    QFile f(QString::fromLocal8Bit(argv[4]));
    f.open(QIODevice::ReadOnly);
    Config::signRequest(&req, QByteArray(argv[1]), QByteArray(argv[3]), f.readAll());
    QTextStream out(stdout);
    foreach (const QByteArray &h, req.rawHeaderList())
        out << h << ": " << req.rawHeader(h) << "\n";
    out << "Target: " << req.url().toEncoded(QUrl::RemoveScheme | QUrl::RemoveAuthority | QUrl::RemoveFragment) << "\n";
    return 0;
}
