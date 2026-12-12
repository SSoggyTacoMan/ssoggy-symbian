#ifndef SYMSPOT_MEDIAKEYS_H
#define SYMSPOT_MEDIAKEYS_H

#include <QObject>
#include <QTimer>

class MediaKeysPrivate;

// The side volume keys, plus play/pause/next/previous from a wired or
// Bluetooth headset, through Symbian's RemCon framework. While Symspot is in
// front, the volume keys change Spotify's volume instead of the phone's.
//
// Symspot also registers with RemCon as an audio player and answers
// Bluetooth AVRCP 1.3 questions (song, artist, album, length, play status),
// so a car stereo or headset with a display shows what is playing, as it
// does for the built-in Music player. NowPlaying feeds it the song.
class MediaKeys : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool available READ available CONSTANT)
    Q_PROPERTY(bool songInfoAvailable READ songInfoAvailable CONSTANT)

public:
    // native = false leaves RemCon out (startup guard, see startupguard.h): no keys, no song info.
    explicit MediaKeys(QObject *parent = 0, bool native = true);
    ~MediaKeys();

    bool available() const;
    // AVRCP song info works (the phone has the RemCon player APIs).
    bool songInfoAvailable() const;

    enum PlayState { Stopped, Playing, Paused };

    // For Bluetooth AVRCP: the current song (id 0: none) and play state.
    void setSong(quint64 id, const QString &title, const QString &artist,
                 const QString &album, int durationMs);
    void setPlayState(PlayState state, int positionMs);

    // Called from the Symbian observer (and for tests on other platforms).
    void handle(int key, int action);

    enum Key { VolumeUp, VolumeDown, PlayPause, Play, Pause, Stop, Next, Previous };
    enum Action { Press, Release, Click };

signals:
    void volumeUp();
    void volumeDown();
    void playPause();
    void play();
    void pause();
    void stop();
    void next();
    void previous();

private slots:
    void repeat();

private:
    void fire(int key);

    MediaKeysPrivate *d;
    QTimer m_repeat;
    int m_held;
};

#endif
