// GETs argv[1..] one after another through the pinning manager and prints one line each:
// "ok" or "refused", then whether the certificate changed. "forget" forgets the pin in between.
#include <QtCore/QCoreApplication>
#include <QtCore/QEventLoop>
#include <QtCore/QStringList>
#include <QtCore/QTextStream>
#include <QtCore/QTimer>
#include <QtNetwork/QNetworkRequest>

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
    for (int i = 2; i < args.size(); ++i) {
        if (args.at(i) == QLatin1String("forget")) {
            trust.forget();
            continue;
        }
        PinningNetworkAccessManager nam(&trust, 0);   // fresh: no kept TLS connection
        QNetworkReply *reply = nam.get(QNetworkRequest(QUrl(args.at(i))));
        QEventLoop loop;
        QObject::connect(reply, SIGNAL(finished()), &loop, SLOT(quit()));
        QTimer::singleShot(10000, &loop, SLOT(quit()));
        loop.exec();
        out << (reply->error() == QNetworkReply::NoError ? "ok" : "refused")
            << (trust.certificateChanged() ? " changed" : "") << endl;
        delete reply;
    }
    return 0;
}
