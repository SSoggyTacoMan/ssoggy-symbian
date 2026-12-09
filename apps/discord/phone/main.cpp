// Symbiscord launcher: a thin native shell around the QML UI.
//
// Dev loop (dev builds only: qmake CONFIG+=dev): if E:\Data\Symbiscord\qml\main.qml
// exists, it is loaded instead of the QML compiled into the .sis. Release builds never
// do this: E:\Data is writable by every app, so loading code from it would let any
// installed app run as Symbiscord, with its network access and saved relay key.

#include <QtGui/QApplication>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QStringList>
#include <QtCore/QUrl>
#include <QtDeclarative/QDeclarativeContext>
#include <QtDeclarative/QDeclarativeEngine>
#include <QtDeclarative/QDeclarativeError>
#include <QtDeclarative/QDeclarativeView>
#include <QtDeclarative/qdeclarative.h>

#include "pinning.h"
#include "native/directsocket.h"
#include "native/imageprovider.h"
#include "native/native.h"
#include "native/pairserver.h"
#include "native/voicerecorder.h"

#ifdef Q_OS_SYMBIAN
#include <eikenv.h>
#include <eikappui.h>
#include <aknenv.h>
#include <aknappui.h>
#endif

static QUrl pickSource()
{
#ifdef SYMBISCORD_DEV
    const char *overrides[] = {
        "E:/Data/Symbiscord/qml/main.qml",   // memory card ("Mass memory" on N8 is E:)
        "F:/Data/Symbiscord/qml/main.qml",   // microSD on N8
        "C:/Data/Symbiscord/qml/main.qml",
    };
    for (unsigned i = 0; i < sizeof(overrides) / sizeof(overrides[0]); ++i) {
        if (QFile::exists(QString::fromLatin1(overrides[i])))
            return QUrl::fromLocalFile(QString::fromLatin1(overrides[i]));
    }
#endif
    return QUrl(QLatin1String("qrc:/qml/main.qml"));
}

// Data\Symbiscord\startup.log on the first drive that takes it: rewritten at every launch
// with the steps reached and, if the UI failed to load, Qt's errors. A phone that shows a
// blank or error screen then says why without a debugger.
static QString startupLog(const QString &text, bool first = false)
{
    const char *dirs[] = { "E:/Data/Symbiscord", "F:/Data/Symbiscord", "C:/Data/Symbiscord" };
    for (unsigned i = 0; i < sizeof(dirs) / sizeof(dirs[0]); ++i) {
        QString dir = QString::fromLatin1(dirs[i]);
#ifndef Q_OS_SYMBIAN
        if (i == 0)
            dir = QDir::tempPath() + QLatin1String("/Symbiscord");
#endif
        if (!QDir().mkpath(dir))
            continue;
        const QString path = dir + QLatin1String("/startup.log");
        QFile file(path);
        QIODevice::OpenMode mode = QIODevice::WriteOnly | QIODevice::Text;
        mode |= first ? QIODevice::Truncate : QIODevice::Append;
        if (!file.open(mode))
            continue;
        const QByteArray record = text.toUtf8() + '\n';
        if (file.write(record) == record.size() && file.flush())
            return path;
    }
    return QString();
}

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName(QLatin1String("Symbiscord"));
    app.setOrganizationName(QLatin1String("Symbiscord"));  // QSettings location for cert pins

#ifdef Q_OS_SYMBIAN
    // Portrait lock at the native level too, so the status pane never rotates mid-chat.
    CAknAppUi *appUi = dynamic_cast<CAknAppUi *>(CEikonEnv::Static()->AppUi());
    if (appUi) {
        TRAP_IGNORE(appUi->SetOrientationL(CAknAppUi::EAppUiOrientationPortrait));
    }
#endif

    QDeclarativeView view;
    QObject::connect(view.engine(), SIGNAL(quit()), &app, SLOT(quit()));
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

    // Direct mode: WebSocket type, native helpers, image://symbiscord/ provider.
    qmlRegisterType<DirectSocket>("Symbiscord", 1, 0, "DirectSocket");
    // Sign in from a computer on the same WLAN (both modes).
    qmlRegisterType<PairServer>("Symbiscord", 1, 0, "PairServer");
    qmlRegisterType<VoiceRecorder>("Symbiscord", 1, 0, "VoiceRecorder");
    static Native native;  // static: outlives the engine, like the factory above
    native.setNetworkAccessManager(namFactory.create(&native));  // PATCH/DELETE, same pinning + headers
    native.clearVoiceCache();  // public folder (see Native::voiceFolder): leave nothing behind
    // Not "native": that is an ES3 reserved word, and Qt 4.7's QML parser rejects it as a name
    // (the whole UI then fails to load and the app shows a white screen).
    view.rootContext()->setContextProperty(QLatin1String("nativeApi"), &native);
    view.engine()->addImageProvider(QLatin1String("symbiscord"), new SymbiscordImageProvider);

    view.rootContext()->setContextProperty(QLatin1String("loadErrors"), QString());
    startupLog(QLatin1String("start ") + pickSource().toString(), true);
    view.setSource(pickSource());
    // qrc QML loads synchronously, so the outcome is known here. Without this, a QML error
    // leaves an empty view: the white screen with no hint of what went wrong.
    if (view.status() == QDeclarativeView::Error || !view.rootObject()) {
        QStringList lines;
        foreach (const QDeclarativeError &e, view.errors())
            lines << e.toString();
        if (lines.isEmpty())
            lines << QLatin1String("main.qml made no root item");
        QString text = lines.join(QLatin1String("\n"));
        const QString logPath = startupLog(QLatin1String("ui failed:\n") + text);
        view.rootContext()->setContextProperty(QLatin1String("startupLogPath"), logPath);
        view.rootContext()->setContextProperty(QLatin1String("loadErrors"), text);
        view.setSource(QUrl(QLatin1String("qrc:/qml/LoadError.qml")));
    } else {
        startupLog(QLatin1String("ui loaded"));
    }
    view.showFullScreen();
    return app.exec();
}
