#include <QApplication>
#include <QDeclarativeContext>
#include <QDeclarativeEngine>
#include <QDeclarativeView>
#include <QUrl>

#include "audiocache.h"
#include "downloads.h"
#include "platform.h"
#include "recorder.h"
#include "relay.h"
#include "storage.h"
#include "uploader.h"

int main(int argc, char *argv[])
{
#ifdef Q_OS_SYMBIAN
    // Belle split-screen keyboard: the conversation stays visible while typing.
    QApplication::setAttribute(Qt::AA_S60DisablePartialScreenInputMode, false);
#endif
    QApplication app(argc, argv);
    // Old name kept: settings (server, key, pinned certificate) live under it on phones that have the app.
    app.setOrganizationName(QLatin1String("BelleChat"));
    app.setApplicationName(QLatin1String("BelleChat"));

    Config config;
    Platform platform;
    AudioCache audio(&config);
    Downloads downloads(&config);
    Recorder recorder;
    Uploader uploader(&config);
    Storage storage;

    QDeclarativeView view;
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    // The QML root paints the whole screen, so skip Qt's background fill and painter-state
    // saves on every frame: noticeably smoother list scrolling on a 680 MHz phone.
    view.setAttribute(Qt::WA_OpaquePaintEvent);
    view.setAttribute(Qt::WA_NoSystemBackground);
    view.viewport()->setAttribute(Qt::WA_OpaquePaintEvent);
    view.viewport()->setAttribute(Qt::WA_NoSystemBackground);
    view.setOptimizationFlags(QGraphicsView::DontSavePainterState);
    view.engine()->setNetworkAccessManagerFactory(new RelayNamFactory);
    QDeclarativeContext *ctx = view.rootContext();
    ctx->setContextProperty(QLatin1String("config"), &config);
    ctx->setContextProperty(QLatin1String("platform"), &platform);
    ctx->setContextProperty(QLatin1String("audioCache"), &audio);
    ctx->setContextProperty(QLatin1String("downloads"), &downloads);
    ctx->setContextProperty(QLatin1String("recorder"), &recorder);
    ctx->setContextProperty(QLatin1String("uploader"), &uploader);
    ctx->setContextProperty(QLatin1String("storage"), &storage);
    view.setSource(QUrl(QLatin1String("qrc:/qml/main.qml")));
#ifdef Q_OS_SYMBIAN
    view.showFullScreen();
#else
    view.resize(360, 640);
    view.show();
#endif
    return app.exec();
}
