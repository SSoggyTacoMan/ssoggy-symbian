#include <QApplication>
#include <QDeclarativeContext>
#include <QDeclarativeEngine>
#include <QDeclarativeView>
#include <QUrl>

#include "audiocache.h"
#include "platform.h"
#include "relay.h"

int main(int argc, char *argv[])
{
#ifdef Q_OS_SYMBIAN
    // Belle split-screen keyboard: the conversation stays visible while typing.
    QApplication::setAttribute(Qt::AA_S60DisablePartialScreenInputMode, false);
#endif
    QApplication app(argc, argv);
    app.setOrganizationName(QLatin1String("BelleChat"));
    app.setApplicationName(QLatin1String("BelleChat"));

    Config config;
    Platform platform;
    AudioCache audio(&config);

    QDeclarativeView view;
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    view.engine()->setNetworkAccessManagerFactory(new RelayNamFactory);
    QDeclarativeContext *ctx = view.rootContext();
    ctx->setContextProperty(QLatin1String("config"), &config);
    ctx->setContextProperty(QLatin1String("platform"), &platform);
    ctx->setContextProperty(QLatin1String("audioCache"), &audio);
    view.setSource(QUrl(QLatin1String("qrc:/qml/main.qml")));
#ifdef Q_OS_SYMBIAN
    view.showFullScreen();
#else
    view.resize(360, 640);
    view.show();
#endif
    return app.exec();
}
