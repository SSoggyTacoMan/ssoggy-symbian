#ifndef SYMSPOT_MEDIAKEYS_H
#define SYMSPOT_MEDIAKEYS_H

#include <QObject>
#include <QTimer>

class MediaKeysPrivate;

// The side volume keys, plus play/pause/next/previous from a wired or
// Bluetooth headset, through Symbian's RemCon framework. While Symspot is in
// front, the volume keys change Spotify's volume instead of the phone's.
class MediaKeys : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool available READ available CONSTANT)

public:
    explicit MediaKeys(QObject *parent = 0);
    ~MediaKeys();

    bool available() const;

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
