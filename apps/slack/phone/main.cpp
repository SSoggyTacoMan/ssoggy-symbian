// Symbslack launcher: a thin native shell around the QML UI.
//
// Dev loop (dev builds only: qmake CONFIG+=dev): if E:\Data\Symbslack\qml\main.qml
// exists, it is loaded instead of the QML compiled into the .sis. Release builds never
// do this: E:\Data is writable by every app, so loading code from it would let any
// installed app run as Symbslack, with its network access and saved relay key.

#include <QtGui/QApplication>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QUrl>
#include <QtDeclarative/QDeclarativeContext>
#include <QtDeclarative/QDeclarativeEngine>
#include <QtDeclarative/QDeclarativeView>

#include "pinning.h"
#include "native/native.h"
#include "native/imageprovider.h"

#ifdef Q_OS_SYMBIAN
#include <eikenv.h>
#include <eikappui.h>
#include <aknenv.h>
#include <aknappui.h>
#endif

static QUrl pickSource()
{
#ifdef SYMBSLACK_DEV
    const char *overrides[] = {
        "E:/Data/Symbslack/qml/main.qml",   // memory card ("Mass memory" on N8 is E:)
        "F:/Data/Symbslack/qml/main.qml",   // microSD on N8
        "C:/Data/Symbslack/qml/main.qml",
    };
    // why: C-array loop, GCCE 4.4 / Qt 4.7 has no range-for
    for (unsigned i = 0; i < sizeof(overrides) / sizeof(overrides[0]); ++i) {  // NOSONAR
        if (QFile::exists(QString::fromLatin1(overrides[i])))
            return QUrl::fromLocalFile(QString::fromLatin1(overrides[i]));
    }
#endif
    return QUrl(QLatin1String("qrc:/qml/main.qml"));
}

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName(QLatin1String("Symbslack"));
    app.setOrganizationName(QLatin1String("Symbslack"));  // QSettings location for cert pins

#ifdef Q_OS_SYMBIAN
    // Portrait lock at the native level too, so the status pane never rotates mid-chat.
    CAknAppUi *appUi = dynamic_cast<CAknAppUi *>(CEikonEnv::Static()->AppUi());
    if (appUi) {
        TRAP_IGNORE(appUi->SetOrientationL(CAknAppUi::EAppUiOrientationPortrait));
    }
#endif

    QDeclarativeView view;
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    // Opaque root: skip clearing/blending the background every frame.
    view.setAttribute(Qt::WA_OpaquePaintEvent);
    view.setAttribute(Qt::WA_NoSystemBackground);
    view.viewport()->setAttribute(Qt::WA_OpaquePaintEvent);
    view.viewport()->setAttribute(Qt::WA_NoSystemBackground);

    // All QML networking (XHR + images) goes through the cert-pinning manager.
    // static: must outlive the view's engine (locals are destroyed in reverse order).
    static PinningNetworkAccessManagerFactory namFactory;
    view.engine()->setNetworkAccessManagerFactory(&namFactory);

    // Direct mode's pictures (avatars, emoji, files) without a relay: image://symbslack/...
    // The engine owns and deletes the provider.
    view.engine()->addImageProvider(QLatin1String("symbslack"), new SymbslackImageProvider);

    // Photo picker and uploads, alerts, links, and direct mode's Slack session.
    static Native native;  // static: outlives the engine, like the factory above
    native.setNetworkAccessManager(namFactory.create(&native));  // same certificate pinning
    // Not "native": that is an ES3 reserved word, and Qt 4.7's QML parser rejects it as a name
    // (the whole UI then fails to load and the app shows a white screen).
    view.rootContext()->setContextProperty(QLatin1String("nativeApi"), &native);

    view.setSource(pickSource());
    view.showFullScreen();
    return app.exec();
}
