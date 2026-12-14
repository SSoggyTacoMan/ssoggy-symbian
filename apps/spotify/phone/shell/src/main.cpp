// Symspot: a thin C++ shell around a QML (Qt Quick 1.1) UI.
//
// The shell provides what QML can't do on Symbian: the live PCM player, the
// volume and headset keys, the WLAN connection, finding the relay, a network
// layer that adds the pairing token and caches covers, the index of music
// files on the phone, and "now playing" for the rest of the phone (home
// screen widget, popups, Bluetooth song info).
//
// The UI is compiled into the app (qrc:/qml/main.qml). For UI work, put a
// relay address in E:\Data\Symspot\dev.txt and the app loads the QML from
// the relay instead, so a change on the computer shows after a restart.

#include <QApplication>
#include <QDeclarativeContext>
#include <QDeclarativeEngine>
#include <QDeclarativeView>
#include <QDir>
#include <QFile>
#include <QStringList>
#include <QTextStream>
#include <QTimer>
#include <QUrl>
#ifndef QT_NO_OPENSSL
#include <QSslConfiguration>
#include <QSslSocket>
#endif

#include "loader.h"
#include "startuplog.h"
#include "startupguard.h"
#include "locallibrary.h"
#include "mediakeys.h"
#include "nowplaying.h"
#include "pcmplayer.h"
#include "relaynet.h"
#include "settings.h"
#include "streamproxy.h"

static const char kVersion[] = "0.3.0";

// The first line of E:\Data\Symspot\dev.txt (or C:), if it is an http URL.
// Debug/dev builds only: release .sis builds (tools/symbuild.py sets NDEBUG) must never
// load QML from the memory card — same hardening as Symbiscord's "no QML from the card".
static QString devQmlBase()
{
#ifndef NDEBUG
    const char *paths[] = {"E:/Data/Symspot/dev.txt", "C:/Data/Symspot/dev.txt"};
    for (unsigned i = 0; i < sizeof(paths) / sizeof(paths[0]); ++i) {
        QFile file(QString::fromLatin1(paths[i]));
        if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
            continue;
        QString line = QTextStream(&file).readLine().trimmed();
        if (line.startsWith(QLatin1String("http://")))
            return line.endsWith(QLatin1Char('/')) ? line.left(line.size() - 1) : line;
    }
#endif
    return QString();
}

// Covers and other cached responses go to the mass memory, which has room.
static QString cacheDir()
{
    if (QDir(QLatin1String("E:/")).exists())
        return QLatin1String("E:/Data/Symspot/cache");
    return QDir::tempPath() + QLatin1String("/symspot-cache");
}

// What this build left out (tools/symbuild.py features), for the Phone test page and Settings.
static QString buildFeatures()
{
    QStringList off;
#ifdef SYMSPOT_NO_HSWIDGET
    off << QLatin1String("widget");
#endif
#ifdef SYMSPOT_NO_REMCON
    off << QLatin1String("keys");
#endif
#ifdef SYMSPOT_NO_PCM
    off << QLatin1String("pcm");
#endif
    return off.isEmpty() ? QString(QLatin1String("full")) : QString(QLatin1String("without ")) + off.join(QLatin1String(", "));
}

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName(QLatin1String("Symspot"));
    app.setOrganizationName(QLatin1String("Symspot"));
    app.setApplicationVersion(QLatin1String(kVersion));
    Q_INIT_RESOURCE(qml);
    // Read how the last launch ended before this one rewrites startup.log: a launch that died in
    // an optional native part leaves that part out now (startupguard.h).
    StartupGuard guard = StartupGuard::decide(
        StartupGuard::readLog(dataDir() + QLatin1String("/startup.log")));
    startupStep("start");
    foreach (const QString &line, guard.skipLines())
        startupStep(line.toLatin1().constData());
    startupStep("ssl, view, network cache");

    bool sslSupported = false;
#ifndef QT_NO_OPENSSL
    // Qt 4.7 may default to SSLv3, which the relay refuses. AnyProtocol lets
    // the phone's OpenSSL pick its best (TLS 1.2 on Reborn, TLS 1.0 on stock
    // Belle).
    sslSupported = QSslSocket::supportsSsl();
    QSslConfiguration ssl = QSslConfiguration::defaultConfiguration();
    ssl.setProtocol(QSsl::AnyProtocol);
    QSslConfiguration::setDefaultConfiguration(ssl);
#endif

    QDeclarativeView view;
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    // No lock on the window: each page sets its own orientationLock. All of
    // them are portrait-only (designed for 360 x 640) except Now Playing,
    // which also turns to landscape like Belle's Music player. Locking the
    // view here would keep that page portrait too. The load-error screen
    // isn't a page; QmlLoader locks the view portrait before showing it.
    view.setAttribute(Qt::WA_OpaquePaintEvent);
    view.setAttribute(Qt::WA_NoSystemBackground);
    view.viewport()->setAttribute(Qt::WA_OpaquePaintEvent);
    view.viewport()->setAttribute(Qt::WA_NoSystemBackground);

    QString cache = cacheDir();
    QDir().mkpath(cache);
    view.engine()->setNetworkAccessManagerFactory(new RelayNamFactory(cache));

    startupStep("settings, relay");
    Settings settings;
    RelayNet relay;
    relay.setBase(settings.value(QLatin1String("relay/base")).toString());
    relay.setToken(settings.value(QLatin1String("relay/token")).toString());
    relay.setPin(settings.value(QLatin1String("relay/pin")).toString());
    startupStep(guard.skipKeys ? "media keys skipped" : "media keys");
    MediaKeys keys(0, !guard.skipKeys);
    startupStep("players");
    RelayNam audioNam;  // the stream gets its own manager: no cache, own connection
    PcmPlayer pcm(&audioNam);
    RelayNam proxyNam;  // MP3 through the local proxy (see streamproxy.h)
    StreamProxy streamProxy(&proxyNam);
    // Music files on the phone itself, played without the relay.
    const QString libraryFile = dataDir() + QLatin1String("/library.dat");
    if (guard.skipLibrary && !QFile::remove(libraryFile))
        // Report it, and don't load the damaged cache below either way.
        guard.notes << QLatin1String("Symspot couldn't delete the damaged music list, so it started without it this once.");
    startupStep("library");
    LocalLibrary library(guard.skipLibrary ? QString() : libraryFile, cache + QLatin1String("/art"));
    RelayNam artNam;    // the home screen widget's covers
    startupStep("now playing");
    NowPlaying nowPlaying(&artNam, &keys, &settings);
    nowPlaying.setWidgetAllowed(!guard.skipWidget);

    QString devBase = devQmlBase();
    QDeclarativeContext *ctx = view.rootContext();
    ctx->setContextProperty("settings", &settings);
    ctx->setContextProperty("relay", &relay);
    ctx->setContextProperty("mediaKeys", &keys);
    ctx->setContextProperty("pcm", &pcm);
    ctx->setContextProperty("streamProxy", &streamProxy);
    ctx->setContextProperty("localLibrary", &library);
    ctx->setContextProperty("nowPlaying", &nowPlaying);
    ctx->setContextProperty("appVersion", QLatin1String(kVersion));
    ctx->setContextProperty("qtVersion", QLatin1String(qVersion()));
    ctx->setContextProperty("sslSupported", sslSupported);
    ctx->setContextProperty("startupNotes", guard.notes.join(QLatin1String("\n")));
#ifdef SYMSPOT_NO_PCM
    ctx->setContextProperty("pcmAvailable", false);
#else
    ctx->setContextProperty("pcmAvailable", true);
#endif
    ctx->setContextProperty("buildFeatures", buildFeatures());
    ctx->setContextProperty("devMode", !devBase.isEmpty());
    ctx->setContextProperty("loadErrors", QString());
    ctx->setContextProperty("loadSource", QString());

    QUrl source = devBase.isEmpty() ? QUrl(QLatin1String("qrc:/qml/main.qml"))
                                    : QUrl(devBase + QLatin1String("/qml/main.qml"));
    QmlLoader shell(&view, source, QUrl(QLatin1String("qrc:/qml/LoadError.qml")));
    startupStep("loading ui");
    shell.start();
    QObject::connect(view.engine(), SIGNAL(quit()), &app, SLOT(quit()));
    startupStep("showing window");
    view.showFullScreen();
    startupStep("shown");
    // A launch that is still up after the widget's start (2 s) counts as a good one.
    StartupMarker running("running");
    QTimer::singleShot(8000, &running, SLOT(write()));

    int rc = app.exec();
    startupStep("closed");
    pcm.stop();
    nowPlaying.shutdown();
    return rc;
}

