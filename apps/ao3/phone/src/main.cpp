#include <QApplication>
#include <QDeclarativeContext>
#include <QDeclarativeEngine>
#include <QDeclarativeView>
#include <QFile>
#include <QUrl>

#include "pinning.h"

// Symao3: AO3 reader for Symbian Belle. Networking is XMLHttpRequest in qml/main.qml, persistence
// is QML LocalStorage in qml/js/Store.js; the only native part pins the relay's certificate.

static QUrl qmlSource()
{
#ifdef SYMAO3_DEV
    // Dev builds only (qmake CONFIG+=dev): if QML is on the phone, load it from there.
    const char *overrides[] = {
        "E:/Data/Symao3/qml/main.qml",   // memory card ("Mass memory" on N8 is E:)
        "F:/Data/Symao3/qml/main.qml",   // microSD on N8
        "C:/Data/Symao3/qml/main.qml",
    };
    for (unsigned i = 0; i < sizeof(overrides) / sizeof(overrides[0]); ++i) {
        if (QFile::exists(QString::fromLatin1(overrides[i])))
            return QUrl::fromLocalFile(QString::fromLatin1(overrides[i]));
    }
#endif
    return QUrl(QLatin1String("qrc:/qml/main.qml"));
}

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setOrganizationName(QLatin1String("Symao3"));
    app.setApplicationName(QLatin1String("Symao3"));

    RelayTrust trust;
    PinningNetworkAccessManagerFactory factory(&trust);   // outlives the view's engine
    QDeclarativeView view;
    view.engine()->setNetworkAccessManagerFactory(&factory);
    view.rootContext()->setContextProperty(QLatin1String("relayTrust"), &trust);
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    view.setSource(qmlSource());
#ifdef Q_OS_SYMBIAN
    view.showFullScreen();
#else
    view.resize(360, 640);
    view.show();
#endif
    return app.exec();
}
