// GETs argv[1..] one after another through the pinning manager and prints one line each:
// "ok", "refused" or "timeout", then whether the certificate changed. In between: "forget" forgets
// the pin, "ca=FILE" trusts that authority as the phone's own store would, and "then=URL" names
// another relay address while the next request is still in the air.
#include <QtCore/QCoreApplication>
#include <QtCore/QEventLoop>
#include <QtCore/QFile>
#include <QtCore/QStringList>
#include <QtCore/QTextStream>
#include <QtCore/QTimer>
#include <QtNetwork/QNetworkRequest>
#include <QtNetwork/QSslSocket>

#include "pinning.h"

int main(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);
    app.setOrganizationName(QLatin1String("Symao3Test"));
    app.setApplicationName(QLatin1String("pinning"));
    QTextStream out(stdout);
    RelayTrust trust;
    const QStringList args = app.arguments();
    trust.setRelayUrl(args.at(1));
    QString then;
    for (int i = 2; i < args.size(); ++i) {
        if (args.at(i) == QLatin1String("forget")) {
            trust.forget();
            continue;
        }
        if (args.at(i).startsWith(QLatin1String("ca="))) {
            QFile pem(args.at(i).mid(3));
            if (!pem.open(QIODevice::ReadOnly))
                return 2;
            QSslSocket::addDefaultCaCertificate(QSslCertificate(pem.readAll()));
            continue;
        }
        if (args.at(i).startsWith(QLatin1String("then="))) {
            then = args.at(i).mid(5);
            continue;
        }
        PinningNetworkAccessManager nam(&trust, 0);   // fresh: no kept TLS connection
        QNetworkReply *reply = nam.get(QNetworkRequest(QUrl(args.at(i))));
        QEventLoop loop;
        QObject::connect(reply, SIGNAL(finished()), &loop, SLOT(quit()));
        QTimer::singleShot(10000, &loop, SLOT(quit()));
        if (!then.isEmpty())
            trust.setRelayUrl(then);
        then.clear();
        loop.exec();
        out << (!reply->isFinished() ? "timeout" : reply->error() == QNetworkReply::NoError ? "ok" : "refused")
            << (trust.certificateChanged() ? " changed" : "") << endl;
        delete reply;
    }
    return 0;
}
