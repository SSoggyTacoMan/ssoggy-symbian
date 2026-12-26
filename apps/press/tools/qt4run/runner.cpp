// qt4run: runs the phone's real main.qml on Qt 4.8 (QtQuick 1.1, the phone has Qt 4.7.4) and lets
// Drive.qml walk through the app. Every warning from the engine is a failure.
//
// usage: qt4run MAIN_QML DRIVE_QML IMPORT_DIR WORK_DIR RELAY_ADDRESS
#include <QtCore/QByteArray>
#include <QtCore/QTextStream>
#include <QtCore/QTimer>
#include <QtCore/QUrl>
#include <QtDeclarative/QDeclarativeComponent>
#include <QtDeclarative/QDeclarativeContext>
#include <QtDeclarative/QDeclarativeEngine>
#include <QtDeclarative/QDeclarativeError>
#include <QtDeclarative/QDeclarativeView>
#include <QtGui/QApplication>
#include <QtGui/QDesktopServices>
#include <QtGui/QGraphicsObject>
#include <QtGui/QPixmap>
#include <cstdio>

#include "runner.h"
#include "../../phone/src/relaytrust.h"

static int g_failures = 0;

static void handler(QtMsgType type, const char *msg)
{
    // console.log is only printed. Pictures that can't be had while Drive.qml plays "no connection" are expected.
    if (type != QtDebugMsg && !QByteArray(msg).endsWith("QML Image: Connection refused"))
        ++g_failures;
    fprintf(stdout, "%s %s\n", type == QtDebugMsg ? "note" : "WARNING", msg);
    fflush(stdout);
}

void Harness::log(const QString &text)
{
    fprintf(stdout, "%s\n", text.toUtf8().constData());
    fflush(stdout);
}

void Harness::fail(const QString &text)
{
    ++g_failures;
    log(QString::fromLatin1("FAILED ") + text);
}

void Harness::shot(const QString &name)
{
    QPixmap::grabWidget(m_view).save(m_work + QLatin1String("/") + name + QLatin1String(".png"));
}

void Harness::open(const QUrl &url)
{
    m_opened << url.toString();
}

void Harness::done()
{
    m_finished = true;
    QCoreApplication::exit(g_failures ? 1 : 0);
}

int main(int argc, char **argv)
{
    qInstallMsgHandler(handler);
    QApplication app(argc, argv);
    if (argc < 6) {
        fprintf(stderr, "usage: qt4run MAIN_QML DRIVE_QML IMPORT_DIR WORK_DIR RELAY_ADDRESS\n");
        return 2;
    }
    QDeclarativeView view;
    Harness harness(&view, QString::fromLocal8Bit(argv[4]));
    // The app opens articles in the browser: here they are only noted.
    QDesktopServices::setUrlHandler(QLatin1String("http"), &harness, "open");
    QDesktopServices::setUrlHandler(QLatin1String("https"), &harness, "open");

    // The phone app's own certificate pinning, pointed at the test's certificate.
    if (!qgetenv("TRUST_CERT").isEmpty())
        view.engine()->setNetworkAccessManagerFactory(
            new RelayNetworkFactory(QLatin1String("127.0.0.1"), QString::fromLocal8Bit(qgetenv("TRUST_CERT"))));
    view.engine()->addImportPath(QString::fromLocal8Bit(argv[3]));
    view.engine()->setOfflineStoragePath(QString::fromLocal8Bit(argv[4]) + QLatin1String("/storage"));
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    view.resize(360, 640);
    view.setSource(QUrl::fromLocalFile(QString::fromLocal8Bit(argv[1])));
    if (view.status() == QDeclarativeView::Error || !view.rootObject()) {
        foreach (const QDeclarativeError &e, view.errors())
            fprintf(stdout, "%s\n", qPrintable(e.toString()));
        return 1;
    }
    view.show();

    QDeclarativeContext context(view.engine()->rootContext());
    context.setContextProperty(QLatin1String("harness"), &harness);
    context.setContextProperty(QLatin1String("app"), static_cast<QObject *>(view.rootObject()));
    context.setContextProperty(QLatin1String("relayAddress"), QString::fromLocal8Bit(argv[5]));
    QDeclarativeComponent component(view.engine(), QUrl::fromLocalFile(QString::fromLocal8Bit(argv[2])));
    QObject *drive = component.create(&context);
    if (!drive) {
        foreach (const QDeclarativeError &e, component.errors())
            fprintf(stdout, "%s\n", qPrintable(e.toString()));
        return 1;
    }
    QTimer::singleShot(150000, &app, SLOT(quit()));    // a stuck run ends
    int code = app.exec();
    if (!harness.finished())
        harness.fail(QLatin1String("the run did not finish"));
    delete drive;
    return g_failures ? 1 : code;
}
