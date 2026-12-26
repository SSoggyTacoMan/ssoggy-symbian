#include <QApplication>
#include <QDeclarativeContext>
#include <QDeclarativeEngine>
#include <QDeclarativeView>
#include <QFile>
#include <QUrl>
#include "attachmentsaver.h"

// Symmagister: Magister for Symbian Belle. Nearly all of the app is QML/JS; this shell only
// boots the view and exposes the attachment downloader (binary save needs Qt C++, not XHR).

static QUrl qmlSource()
{
#ifdef SYMMAGISTER_DEV
    // Dev builds only (qmake CONFIG+=dev): if QML is on the phone, load it from there.
    const char *overrides[] = {
        "E:/Data/Symmagister/qml/main.qml",   // memory card ("Mass memory" on N8 is E:)
        "F:/Data/Symmagister/qml/main.qml",   // microSD on N8
        "C:/Data/Symmagister/qml/main.qml",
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
    QApplication::setOrganizationName(QLatin1String("Symmagister"));
    QApplication::setApplicationName(QLatin1String("Symmagister"));
    QApplication::setApplicationVersion(QLatin1String("0.1.0"));

    AttachmentSaver saver;
    QDeclarativeView view;
    QObject::connect(view.engine(), SIGNAL(quit()), &app, SLOT(quit()));
    view.rootContext()->setContextProperty(QLatin1String("downloader"), &saver);
    view.rootContext()->setContextProperty(QLatin1String("appVersion"), QApplication::applicationVersion());
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    view.setSource(qmlSource());
#ifdef Q_OS_SYMBIAN
    view.showFullScreen();
#else
    view.resize(360, 640);
    view.show();
#endif
    return QApplication::exec();
}
