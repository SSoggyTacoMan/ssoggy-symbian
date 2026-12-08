#include <QApplication>
#include <QDeclarativeContext>
#include <QDeclarativeEngine>
#include <QDeclarativeView>
#include <QUrl>

#include "bundle.h"
#include "config.h"
#include "fetcher.h"
#include "installer.h"
#include "sisregistry.h"

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setOrganizationName(QLatin1String("Symstore"));
    app.setApplicationName(QLatin1String("Symstore"));

    Config config;
    Fetcher fetcher(&config);
    Installer installer;
    Bundle bundle;
    SisRegistry registry;
    installer.cleanup();   // leftovers of earlier downloads

    QDeclarativeView view;
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    QDeclarativeContext *ctx = view.rootContext();
    ctx->setContextProperty(QLatin1String("config"), &config);
    ctx->setContextProperty(QLatin1String("fetcher"), &fetcher);
    ctx->setContextProperty(QLatin1String("installer"), &installer);
    ctx->setContextProperty(QLatin1String("bundle"), &bundle);
    ctx->setContextProperty(QLatin1String("registry"), &registry);
    view.setSource(QUrl(QLatin1String("qrc:/qml/main.qml")));
#ifdef Q_OS_SYMBIAN
    view.showFullScreen();
#else
    view.resize(360, 640);
    view.show();
#endif
    return app.exec();
}
