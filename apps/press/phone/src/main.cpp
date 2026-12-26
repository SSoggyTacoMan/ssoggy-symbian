#include <QApplication>
#include <QDeclarativeView>
#include <QFile>
#include <QUrl>

// Sympress: RSS reader for Symbian Belle. Pure QML (no context properties): networking is
// XMLHttpRequest in qml/js/api.js, storage is QML LocalStorage in qml/js/cache.js.

static QUrl qmlSource()
{
#ifdef SYMPRESS_DEV
    // Dev builds only (qmake CONFIG+=dev): if QML is on the phone, load it from there.
    const char *overrides[] = {
        "E:/Data/Sympress/qml/main.qml",   // memory card ("Mass memory" on N8 is E:)
        "F:/Data/Sympress/qml/main.qml",   // microSD on N8
        "C:/Data/Sympress/qml/main.qml",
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
    app.setOrganizationName(QLatin1String("Sympress"));
    app.setApplicationName(QLatin1String("Sympress"));

    QDeclarativeView view;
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
