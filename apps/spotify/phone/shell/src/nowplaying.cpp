#include "nowplaying.h"

#include <QApplication>
#include <QDebug>
#include <QDir>
#include <QEvent>
#include <QFile>
#include <QHash>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>

#include "mediakeys.h"
#include "settings.h"
#include "startuplog.h"

static const char kPopupsKey[] = "ui/popups";

#ifdef Q_OS_SYMBIAN
#include <akndiscreetpopup.h>
#include <aknsconstants.h>
#include <apgtask.h>
#include <avkon.hrh>
#include <coemain.h>
// SYMSPOT_NO_HSWIDGET (the qmake cross-check build, shell/symspot.pro): no home screen widget. Its
// header hsexception.h doesn't compile with the Qt SDK's GCCE 4.4.1, and leaving it out also leaves
// out hswidgetpublisher.dll, which tells whether that library is what keeps Symspot from starting.
#ifndef SYMSPOT_NO_HSWIDGET
#include <hsdataobserver.h>
#include <hsexception.h>
#include <hswidget.h>
#include <hswidgetpublisher.h>
#include <string>
#endif

// Symspot's UID3 (project.json). The home screen opens the app by it when
// the widget is tapped while Symspot isn't running, and a tap on a popup
// brings it to the front.
static const TUid KAppUid = { 0xE5F07A01 };
static const char kWidgetId[] = "0xE5F07A01";
static const char kWidgetName[] = "Symspot";
static const char kAppIcon[] = "uid(0xE5F07A01)";

#ifndef SYMSPOT_NO_HSWIDGET
static std::string utf8(const QString &s)
{
    QByteArray bytes = s.toUtf8();
    return std::string(bytes.constData(), bytes.size());
}

#endif

static TPtrC16 ptr(const QString &s)
{
    return TPtrC16(reinterpret_cast<const TUint16 *>(s.utf16()), s.length());
}

#ifndef SYMSPOT_NO_HSWIDGET
// The home screen widget, through the HS Widget Publisher API. Its calls
// throw HsException on failure; nothing here lets one escape into Qt.
class NowPlayingWidget : public Hs::IHsDataObserver
{
public:
    explicit NowPlayingWidget(NowPlaying *owner)
        : q(owner), m_publisher(0), m_widget(0), m_gaveUp(false)
    {
        try {
            m_publisher = new Hs::HsWidgetPublisher(this);
        } catch (...) {
            m_publisher = 0;
        }
    }

    ~NowPlayingWidget()
    {
        try {
            delete m_publisher;
        } catch (...) {
        }
    }

    bool ok() const { return m_publisher != 0; }

    // Three lines and an image: `image` is a file path, or "" for the app icon.
    bool publish(const QString &line1, const QString &line2, const QString &line3,
                 const QString &image)
    {
        if (!m_publisher)
            return false;
        if (!m_widget) {
            // Every layout was refused once: don't retry on each update.
            if (m_gaveUp || !create()) {
                m_gaveUp = true;
                return false;
            }
        }
        try {
            m_widget->setItem("image1", image.isEmpty() ? std::string(kAppIcon) : utf8(image));
            m_widget->setItem("text1", utf8(line1));
            m_widget->setItem("text2", utf8(line2));
            m_widget->setItem("text3", utf8(line3));
            m_publisher->publishHsWidget(*m_widget);
            return true;
        } catch (...) {
            return false;
        }
    }

    void handleEvent(std::string, Hs::IHsDataObserver::EEvent aEvent)
    {
        q->widgetEvent(int(aEvent));
    }

    void handleItemEvent(std::string, std::string, Hs::IHsDataObserver::EItemEvent aEvent)
    {
        if (aEvent == Hs::IHsDataObserver::ESelect)
            q->widgetTapped();
    }

private:
    // The richest layout this phone accepts: cover and three lines, else
    // fewer lines. (Belle's templates aren't documented in the SDK, so this
    // tries them in order instead of trusting one name.)
    bool create()
    {
        static const char *const templates[] = {"threerows", "tworows", "onerow"};
        for (unsigned i = 0; i < sizeof(templates) / sizeof(templates[0]); ++i) {
            std::string name(templates[i]);
            Hs::HsWidget *widget = 0;
            try {
                widget = &m_publisher->createHsWidgetWithDesc(
                    name, kWidgetName, kWidgetId,
                    "The song playing in Symspot. Tap to open.", kAppIcon);
            } catch (Hs::HsException &e) {
                if (e.getReason() != KErrAlreadyExists)
                    continue;
                try {
                    widget = &m_publisher->getHsWidget(name, kWidgetName, kWidgetId);
                } catch (...) {
                    continue;
                }
            } catch (...) {
                continue;
            }
            try {
                widget->setItem("image1", std::string(kAppIcon));
                widget->setItem("text1", std::string(kWidgetName));
                m_publisher->publishHsWidget(*widget);
                m_widget = widget;
                return true;
            } catch (...) {
                try {
                    m_publisher->removeHsWidget(name, kWidgetName, kWidgetId);
                } catch (...) {
                }
            }
        }
        return false;
    }

    NowPlaying *q;
    Hs::HsWidgetPublisher *m_publisher;
    Hs::HsWidget *m_widget;   // owned by m_publisher
    bool m_gaveUp;
};
#else
class NowPlayingWidget
{
public:
    explicit NowPlayingWidget(NowPlaying *) {}
    bool ok() const { return false; }
    bool publish(const QString &, const QString &, const QString &, const QString &) { return false; }
};
#endif

static void showPopup(const QString &title, const QString &text)
{
    // Tapping the popup opens Symspot (KAppUid).
    TRAP_IGNORE(CAknDiscreetPopup::ShowGlobalPopupL(
        ptr(title), ptr(text), KAknsIIDNone, KNullDesC, 0, 0,
        KAknDiscreetPopupDurationLong, 0, NULL, KAppUid));
}

void NowPlaying::bringToFront()
{
    CCoeEnv *env = CCoeEnv::Static();
    if (!env)
        return;
    TApaTaskList tasks(env->WsSession());
    TApaTask task = tasks.FindApp(KAppUid);
    if (task.Exists())
        task.BringToForeground();
}

void NowPlaying::sendToBackground()
{
    CCoeEnv *env = CCoeEnv::Static();
    if (!env)
        return;
    // Found by UID like bringToFront(), so this needs only apgrfx.
    TApaTaskList tasks(env->WsSession());
    TApaTask task = tasks.FindApp(KAppUid);
    if (task.Exists())
        task.SendToBackground();
}

static QString coverDir()
{
    if (QDir(QLatin1String("E:/")).exists())
        return QLatin1String("E:/Data/Symspot/widget");
    return QLatin1String("C:/Data/Symspot/widget");
}

#else

// Other platforms (desktop test builds): no home screen, no popups.
class NowPlayingWidget
{
public:
    explicit NowPlayingWidget(NowPlaying *) {}
    bool ok() const { return false; }
    bool publish(const QString &, const QString &, const QString &, const QString &) { return false; }
};

static void showPopup(const QString &title, const QString &text)
{
    qDebug() << "now playing:" << title << "-" << text;
}

void NowPlaying::bringToFront() {}

void NowPlaying::sendToBackground()
{
    qDebug() << "now playing: sent to the background";
}

static QString coverDir()
{
    return QDir::tempPath() + QLatin1String("/symspot-widget");
}

#endif

NowPlaying::NowPlaying(QNetworkAccessManager *nam, MediaKeys *keys, Settings *settings,
                       QObject *parent)
    : QObject(parent), m_nam(nam), m_keys(keys), m_settings(settings), m_widget(0),
      m_coverSlot(0), m_durationMs(0), m_playing(false), m_positionMs(0),
      m_popups(true), m_widgetOk(false), m_appActive(true), m_announced(true),
      m_widgetAllowed(true)
{
    QVariant stored = m_settings->value(QLatin1String(kPopupsKey), true);
    // QSettings' INI files keep booleans as the text "true"/"false".
    m_popups = stored.toString() != QLatin1String("false");

    m_announceTimer.setSingleShot(true);
    // Wait for skipping to settle: one popup for where you land.
    m_announceTimer.setInterval(1500);
    connect(&m_announceTimer, SIGNAL(timeout()), this, SLOT(announce()));
    // Bluetooth position updates while playing (AVRCP wants about 1 s).
    m_tickTimer.setInterval(1000);
    connect(&m_tickTimer, SIGNAL(timeout()), this, SLOT(tick()));

    qApp->installEventFilter(this);
    // The home screen widget talks to the phone's content publishing server, and that is not
    // tried on an N8 yet. Start it once the UI is on screen, so a slow or failing server can
    // never keep Symspot from opening.
    QTimer::singleShot(2000, this, SLOT(startWidget()));
}

void NowPlaying::startWidget()
{
    if (m_widget)
        return;
    if (!m_widgetAllowed) {
        startupStep("widget skipped");
        return;
    }
    // startup.log: if Symspot dies in here, the next launch leaves the widget out.
    startupStep("widget start");
    m_widget = new NowPlayingWidget(this);
    publish();
    startupStep(m_widget->ok() ? "widget ok" : "widget unavailable");
}

NowPlaying::~NowPlaying()
{
    qApp->removeEventFilter(this);
    delete m_widget;
}

void NowPlaying::setPopups(bool on)
{
    if (on == m_popups)
        return;
    m_popups = on;
    m_settings->setValue(QLatin1String(kPopupsKey), on ? QLatin1String("true") : QLatin1String("false"));
    emit popupsChanged();
}

bool NowPlaying::widgetAvailable() const
{
    return m_widgetOk;
}

bool NowPlaying::bluetoothInfo() const
{
    return m_keys && m_keys->songInfoAvailable();
}

void NowPlaying::setTrack(const QString &uri, const QString &title, const QString &artist,
                          const QString &album, int durationMs, const QString &coverUrl)
{
    if (uri.isEmpty()) {
        clear();
        return;
    }
    bool newSong = uri != m_uri;
    // Episodes and local files can change details without a new URI.
    bool changed = newSong || title != m_title || artist != m_artist || album != m_album
                   || durationMs != m_durationMs;
    bool newCover = coverUrl != m_coverUrl;
    m_uri = uri;
    m_title = title;
    m_artist = artist;
    m_album = album;
    m_durationMs = qMax(0, durationMs);
    m_coverUrl = coverUrl;

    if (changed && m_keys) {
        // A stable, non-zero id per song for Bluetooth.
        quint64 id = (quint64(qHash(uri)) << 1) | 1;
        m_keys->setSong(id, title, artist, album, m_durationMs);
        m_keys->setPlayState(m_playing ? MediaKeys::Playing : MediaKeys::Paused, positionNow());
    }
    if (newSong) {
        // Seen on screen already, or to be announced once skipping settles.
        m_announced = m_appActive;
        if (!m_announced)
            m_announceTimer.start();
    }
    if (changed)
        publish();
    if (newCover)
        fetchCover();
}

void NowPlaying::setPlayback(bool playing, int positionMs)
{
    bool changed = playing != m_playing;
    m_playing = playing;
    m_positionMs = qMax(0, positionMs);
    m_positionAt.start();
    if (m_keys && !m_uri.isEmpty())
        m_keys->setPlayState(playing ? MediaKeys::Playing : MediaKeys::Paused, m_positionMs);
    if (playing && bluetoothInfo())
        m_tickTimer.start();
    else
        m_tickTimer.stop();
    if (changed)
        publish();
}

void NowPlaying::clear()
{
    m_announceTimer.stop();
    m_tickTimer.stop();
    bool had = !m_uri.isEmpty();
    m_uri.clear();
    m_title.clear();
    m_artist.clear();
    m_album.clear();
    m_coverUrl.clear();
    m_coverFile.clear();
    m_durationMs = 0;
    m_playing = false;
    m_positionMs = 0;
    if (m_coverReply) {
        QNetworkReply *old = m_coverReply;
        m_coverReply = 0;
        old->abort();
    }
    if (had && m_keys) {
        m_keys->setSong(0, QString(), QString(), QString(), 0);
        m_keys->setPlayState(MediaKeys::Stopped, -1);
    }
    publish();
}

void NowPlaying::shutdown()
{
    clear();
}

bool NowPlaying::eventFilter(QObject *obj, QEvent *event)
{
    if (obj == qApp) {
        if (event->type() == QEvent::ApplicationActivate) {
            m_appActive = true;
            // You're looking at it now: no popup for this song.
            m_announced = true;
            m_announceTimer.stop();
        } else if (event->type() == QEvent::ApplicationDeactivate) {
            m_appActive = false;
        }
    }
    return QObject::eventFilter(obj, event);
}

// Whether a new song gets a popup. Runs 1.5 s after the song changed (so
// skipping through five songs gives one popup, for where you landed).
bool NowPlaying::shouldAnnounce() const
{
    return m_popups && !m_appActive && !m_announced && m_playing && !m_title.isEmpty();
}

void NowPlaying::announce()
{
    if (shouldAnnounce())
        showPopup(m_title, m_artist);
    m_announced = true;
}

void NowPlaying::publish()
{
    QString line1, line2, line3;
    if (m_uri.isEmpty()) {
        line1 = QLatin1String("Symspot");
        line2 = QLatin1String("Nothing playing");
        line3 = QLatin1String("Tap to open");
    } else {
        line1 = m_title;
        line2 = m_artist;
        line3 = m_playing ? m_album : QLatin1String("Paused");
    }
    QString key = line1 + QLatin1Char('\n') + line2 + QLatin1Char('\n') + line3
                  + QLatin1Char('\n') + m_coverFile;
    if (key == m_published && m_widgetOk)
        return;
    bool ok = m_widget && m_widget->publish(line1, line2, line3, m_coverFile);
    m_published = ok ? key : QString();
    if (ok != m_widgetOk) {
        m_widgetOk = ok;
        emit widgetChanged();
        // The widget came back (added to the home screen, say): fetchCover()
        // skipped this song's cover while it was away.
        if (ok && !m_coverReply && m_coverFile.isEmpty() && !m_coverUrl.isEmpty())
            fetchCover();
    }
}

void NowPlaying::fetchCover()
{
    // Already on its way (publish() asked for it when the widget came back).
    if (m_coverReply && m_widgetOk && m_coverReply->request().url() == QUrl(m_coverUrl))
        return;
    if (m_coverReply) {
        // Clear first: abort() emits finished() at once.
        QNetworkReply *old = m_coverReply;
        m_coverReply = 0;
        old->abort();
    }
    if (!m_widgetOk || !m_nam || m_coverUrl.isEmpty()) {
        if (!m_coverFile.isEmpty()) {
            m_coverFile.clear();
            publish();
        }
        return;
    }
    // Until the new cover arrives the widget keeps the last one (a moment).
    m_coverReply = m_nam->get(QNetworkRequest(QUrl(m_coverUrl)));
    connect(m_coverReply, SIGNAL(finished()), this, SLOT(onCoverFinished()));
}

void NowPlaying::onCoverFinished()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply)
        return;
    reply->deleteLater();
    if (reply != m_coverReply)
        return;   // a newer song's cover is on its way
    m_coverReply = 0;
    QByteArray data;
    if (reply->error() == QNetworkReply::NoError)
        data = reply->readAll();
    if (data.isEmpty()) {
        m_coverFile.clear();
        publish();
        return;
    }
    QString dir = coverDir();
    QDir().mkpath(dir);
    // The home screen may keep an image it already loaded from the same
    // path, so alternate between two files.
    m_coverSlot = 1 - m_coverSlot;
    QString path = dir + QLatin1String("/cover") + QString::number(m_coverSlot)
                   + QLatin1String(".jpg");
    QFile file(path);
    if (!file.open(QIODevice::WriteOnly) || file.write(data) != data.size()) {
        m_coverFile.clear();
    } else {
        file.close();
        m_coverFile = QDir::toNativeSeparators(path);
    }
    publish();
}

void NowPlaying::tick()
{
    if (m_keys && m_playing && !m_uri.isEmpty())
        m_keys->setPlayState(MediaKeys::Playing, positionNow());
}

int NowPlaying::positionNow() const
{
    int pos = m_positionMs;
    if (m_playing && m_positionAt.isValid())
        pos += m_positionAt.elapsed();
    if (m_durationMs > 0)
        pos = qMin(pos, m_durationMs);
    return pos;
}

// The widget's callbacks may come from the home screen API's own thread:
// hand them to the main thread.
void NowPlaying::widgetEvent(int event)
{
    QMetaObject::invokeMethod(this, "onWidgetEvent", Qt::QueuedConnection, Q_ARG(int, event));
}

void NowPlaying::widgetTapped()
{
    QMetaObject::invokeMethod(this, "onWidgetTapped", Qt::QueuedConnection);
}

void NowPlaying::onWidgetEvent(int event)
{
#if defined(Q_OS_SYMBIAN) && !defined(SYMSPOT_NO_HSWIDGET)
    // Added to the home screen, or the home screen is reading again:
    // send the current song (the home screen may have dropped it).
    if (event == Hs::IHsDataObserver::EActivate || event == Hs::IHsDataObserver::EResume) {
        m_published.clear();
        publish();
    }
#else
    Q_UNUSED(event);
#endif
}

void NowPlaying::onWidgetTapped()
{
    bringToFront();
}
