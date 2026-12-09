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
#include <QTextStream>
#include <QUrl>
#ifndef QT_NO_OPENSSL
#include <QSslConfiguration>
#include <QSslSocket>
#endif

#include "loader.h"
#include "locallibrary.h"
#include "mediakeys.h"
#include "nowplaying.h"
#include "pcmplayer.h"
#include "relaynet.h"
#include "settings.h"
#include "streamproxy.h"

static const char kVersion[] = "0.2.0";

// The first line of E:\Data\Symspot\dev.txt (or C:), if it is an http URL.
static QString devQmlBase()
{
    const char *paths[] = {"E:/Data/Symspot/dev.txt", "C:/Data/Symspot/dev.txt"};
    for (unsigned i = 0; i < sizeof(paths) / sizeof(paths[0]); ++i) {
        QFile file(QString::fromLatin1(paths[i]));
        if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
            continue;
        QString line = QTextStream(&file).readLine().trimmed();
        if (line.startsWith(QLatin1String("http://")))
            return line.endsWith(QLatin1Char('/')) ? line.left(line.size() - 1) : line;
    }
    return QString();
}

// Symspot's own files go to the mass memory, which has room.
static QString dataDir()
{
    if (QDir(QLatin1String("E:/")).exists())
        return QLatin1String("E:/Data/Symspot");
    return QDir::tempPath() + QLatin1String("/symspot");
}

// Covers and other cached responses go to the mass memory, which has room.
static QString cacheDir()
{
    if (QDir(QLatin1String("E:/")).exists())
        return QLatin1String("E:/Data/Symspot/cache");
    return QDir::tempPath() + QLatin1String("/symspot-cache");
}

// E:\Data\Symspot\startup.log, rewritten at every launch. Each step writes its line before it
// runs, so if Symspot closes before its window shows, the last line names the step it died in.
// The UI's outcome ("ui loaded" or "ui failed") is written once QML loading has finished.
static void startupStep(const char *what)
{
    static bool first = true;
    QDir().mkpath(dataDir());
    QFile file(dataDir() + QLatin1String("/startup.log"));
    if (!file.open(first ? (QIODevice::WriteOnly | QIODevice::Truncate) : (QIODevice::WriteOnly | QIODevice::Append)))
        return;
    first = false;
    file.write(what);
    file.write("\n");
    file.flush();
}

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    app.setApplicationName(QLatin1String("Symspot"));
    app.setOrganizationName(QLatin1String("Symspot"));
    app.setApplicationVersion(QLatin1String(kVersion));
    Q_INIT_RESOURCE(qml);
    startupStep("start");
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
    startupStep("media keys");
    MediaKeys keys;
    startupStep("players");
    RelayNam audioNam;  // the stream gets its own manager: no cache, own connection
    PcmPlayer pcm(&audioNam);
    RelayNam proxyNam;  // MP3 through the local proxy (see streamproxy.h)
    StreamProxy streamProxy(&proxyNam);
    // Music files on the phone itself, played without the relay.
    startupStep("library");
    LocalLibrary library(dataDir() + QLatin1String("/library.dat"), cache + QLatin1String("/art"));
    RelayNam artNam;    // the home screen widget's covers
    startupStep("now playing");
    NowPlaying nowPlaying(&artNam, &keys, &settings);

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
    ctx->setContextProperty("devMode", !devBase.isEmpty());
    ctx->setContextProperty("loadErrors", QString());
    ctx->setContextProperty("loadSource", QString());

    QUrl source = devBase.isEmpty() ? QUrl(QLatin1String("qrc:/qml/main.qml"))
                                    : QUrl(devBase + QLatin1String("/qml/main.qml"));
    QmlLoader shell(&view, source, QUrl(QLatin1String("qrc:/qml/LoadError.qml")));
    shell.setReporter(startupStep);   // "ui loaded" or "ui failed" once loading finishes
    startupStep("loading ui");
    shell.start();
    QObject::connect(view.engine(), SIGNAL(quit()), &app, SLOT(quit()));
    startupStep("showing window");
    view.showFullScreen();
    startupStep("shown");

    int rc = app.exec();
    pcm.stop();
    nowPlaying.shutdown();
    return rc;
}

