#include <QtGui/QApplication>
#include <QtDeclarative/QDeclarativeView>
#include <QtDeclarative/QDeclarativeContext>
#include <QtNetwork/QSslSocket>
#include <QtCore/QUrl>

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);

    QDeclarativeView view;
    QDeclarativeContext *ctx = view.rootContext();
    ctx->setContextProperty("qtRuntime", QString::fromLatin1(qVersion()));
    ctx->setContextProperty("qtBuild", QString::fromLatin1(QT_VERSION_STR));
    ctx->setContextProperty("sslSupported", QSslSocket::supportsSsl());
#ifdef Q_OS_SYMBIAN
    ctx->setContextProperty("symbianVersion", int(QSysInfo::symbianVersion()));
    ctx->setContextProperty("s60Version", int(QSysInfo::s60Version()));
#else
    ctx->setContextProperty("symbianVersion", -1);
    ctx->setContextProperty("s60Version", -1);
#endif

    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    view.setSource(QUrl(QLatin1String("qrc:/qml/main.qml")));
    view.showFullScreen();
    return app.exec();
}
