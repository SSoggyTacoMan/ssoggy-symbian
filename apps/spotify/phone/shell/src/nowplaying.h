#ifndef SYMSPOT_NOWPLAYING_H
#define SYMSPOT_NOWPLAYING_H

#include <QObject>
#include <QPointer>
#include <QString>
#include <QTime>
#include <QTimer>

class MediaKeys;
class NowPlayingWidget;
class QNetworkAccessManager;
class QNetworkReply;
class Settings;

// Tells the rest of the phone what Symspot is playing, the way Belle's own
// Music player does:
//
// - a home screen widget (cover, song, artist; tap it to open Symspot),
// - a small Belle popup with the new song while Symspot is in the background,
// - song details and play state for Bluetooth car stereos and headsets
//   (through MediaKeys, which owns the RemCon session).
//
// QML calls setPlayback() and setTrack() after each state update from the
// relay; everything else happens here.
class NowPlaying : public QObject
{
    Q_OBJECT
    // Show a popup for each new song while Symspot is in the background.
    Q_PROPERTY(bool popups READ popups WRITE setPopups NOTIFY popupsChanged)
    // The home screen widget could be published (the phone has the API).
    Q_PROPERTY(bool widgetAvailable READ widgetAvailable NOTIFY widgetChanged)
    // Bluetooth song info is available.
    Q_PROPERTY(bool bluetoothInfo READ bluetoothInfo CONSTANT)

public:
    NowPlaying(QNetworkAccessManager *nam, MediaKeys *keys, Settings *settings,
               QObject *parent = 0);
    ~NowPlaying();
    // false: never start the home screen widget (startup guard, see startupguard.h).
    void setWidgetAllowed(bool allowed) { m_widgetAllowed = allowed; }

    bool popups() const { return m_popups; }
    void setPopups(bool on);
    bool widgetAvailable() const;
    bool bluetoothInfo() const;

    // The current song. `coverUrl` is a relay image URL (small: about 120 px).
    Q_INVOKABLE void setTrack(const QString &uri, const QString &title, const QString &artist,
                              const QString &album, int durationMs, const QString &coverUrl);
    Q_INVOKABLE void setPlayback(bool playing, int positionMs);
    // Nothing is playing (signed out, unpaired).
    Q_INVOKABLE void clear();

    // Hide Symspot behind the other apps and keep it running, the way Back
    // does in Belle's own Music player while a song plays. It stays in the
    // task switcher; the widget or a popup brings it back.
    Q_INVOKABLE void sendToBackground();

    // At exit: leave the widget saying "tap to open" instead of a song that
    // is no longer being followed.
    void shutdown();

    // Called by the widget glue (any thread).
    void widgetEvent(int event);
    void widgetTapped();

signals:
    void popupsChanged();
    void widgetChanged();

protected:
    bool eventFilter(QObject *obj, QEvent *event);

private slots:
    void startWidget();
    void onCoverFinished();
    void announce();
    void tick();
    void onWidgetEvent(int event);
    void onWidgetTapped();

private:
    bool shouldAnnounce() const;
    void publish();
    void fetchCover();
    int positionNow() const;
    static void bringToFront();

    QNetworkAccessManager *m_nam;
    MediaKeys *m_keys;
    Settings *m_settings;
    NowPlayingWidget *m_widget;
    QPointer<QNetworkReply> m_coverReply;

    QString m_uri;
    QString m_title;
    QString m_artist;
    QString m_album;
    QString m_coverUrl;
    QString m_coverFile;   // the image the widget shows, "" for the app icon
    QString m_published;   // what the widget shows now, to skip repeats
    int m_coverSlot;       // alternate files so the home screen reloads the image
    int m_durationMs;
    bool m_playing;
    int m_positionMs;
    QTime m_positionAt;    // when m_positionMs was true

    bool m_popups;
    bool m_widgetOk;       // the last publish worked
    bool m_appActive;
    bool m_announced;      // the current song was announced (or seen in front)
    bool m_widgetAllowed;  // false after the widget killed a launch (startupguard.h)
    QTimer m_announceTimer;
    QTimer m_tickTimer;
};

#endif
