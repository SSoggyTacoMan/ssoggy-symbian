#include <QApplication>
#include <QDeclarativeView>
#include <QUrl>

// Symao3: AO3 reader for Symbian Belle. Pure QML (no context properties): networking is
// XMLHttpRequest in qml/main.qml, persistence is QML LocalStorage in qml/js/Store.js.
int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setOrganizationName(QLatin1String("Symao3"));
    app.setApplicationName(QLatin1String("Symao3"));

    QDeclarativeView view;
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    view.setSource(QUrl(QLatin1String("qrc:/qml/main.qml")));
#ifdef Q_OS_SYMBIAN
    view.showFullScreen();
#else
    view.resize(360, 640);
    view.show();
#endif
    return app.exec();
}
