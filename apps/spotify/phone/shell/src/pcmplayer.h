#ifndef SYMSPOT_PCMPLAYER_H
#define SYMSPOT_PCMPLAYER_H

#include <QAudio>
#include <QByteArray>
#include <QObject>
#include <QTimer>

class QAudioOutput;
class QIODevice;
class QNetworkAccessManager;
class QNetworkReply;

// Plays the relay's live PCM stream (s16le, 44.1 kHz, stereo) through
// QAudioOutput, so the app owns the buffer completely (no media framework
// with its own ideas about streams; see PLAN.md, D4).
//
// The relay ends the stream when you skip or seek elsewhere (a new "epoch").
// The player then reconnects at once and throws away what it had buffered.
// When the connection drops by itself it reconnects with backoff and keeps
// playing what is still buffered meanwhile.
class PcmPlayer : public QObject
{
    Q_OBJECT
    // stopped | connecting | buffering | playing | paused | error
    Q_PROPERTY(QString status READ status NOTIFY statusChanged)
    Q_PROPERTY(QString errorString READ errorString NOTIFY statusChanged)
    Q_PROPERTY(bool active READ active NOTIFY activeChanged)
    Q_PROPERTY(int epoch READ epoch NOTIFY epochChanged)
    // Audio received but not heard yet. The UI subtracts it from Spotify's
    // position, so the progress bar matches what you hear.
    Q_PROPERTY(int bufferedMs READ bufferedMs NOTIFY bufferChanged)
    // How much audio to gather before starting. The app sets the floor
    // (short on a home WLAN, longer for a relay across the internet); each
    // underrun while playing adds to it, up to a limit, so a jittery
    // connection settles instead of stuttering again and again.
    Q_PROPERTY(int startBufferMs READ startBufferMs WRITE setStartBufferMs NOTIFY bufferChanged)
    Q_PROPERTY(int targetBufferMs READ targetBufferMs NOTIFY bufferChanged)
    Q_PROPERTY(int underruns READ underruns NOTIFY bufferChanged)

public:
    explicit PcmPlayer(QNetworkAccessManager *nam, QObject *parent = 0);
    ~PcmPlayer();

    QString status() const { return m_status; }
    QString errorString() const { return m_error; }
    bool active() const { return m_wanted; }
    int epoch() const { return m_streamEpoch; }
    int bufferedMs() const;
    int startBufferMs() const { return m_floorMs; }
    void setStartBufferMs(int ms);
    int targetBufferMs() const { return m_startMs; }
    int underruns() const { return m_underruns; }

    Q_INVOKABLE void play(const QString &url);
    Q_INVOKABLE void stop();
    Q_INVOKABLE void setPaused(bool paused);
    // The state long-poll saw a new epoch: drop old audio now rather than
    // waiting for the relay to close the stream.
    Q_INVOKABLE void expectEpoch(int epoch);

signals:
    void statusChanged();
    void activeChanged();
    void epochChanged();
    void bufferChanged();
    // Another app (a phone call, an alarm) took the phone's sound while we
    // played. QML pauses Spotify then, as Belle's own music player does.
    void interrupted();

private slots:
    void onMetaData();
    void onReadyRead();
    void onFinished();
    void pump();
    void reconnect();
    void onAudioState(QAudio::State state);

private:
    void connectStream();
    void dropReply();
    void flush();
    bool ensureOutput();
    void setStatus(const QString &status, const QString &error = QString());
    int available() const { return m_buffer.size() - m_readPos; }

    QNetworkAccessManager *m_nam;
    QNetworkReply *m_reply;
    QAudioOutput *m_output;
    QIODevice *m_device;
    QByteArray m_buffer;
    int m_readPos;
    QString m_url;
    QString m_status;
    QString m_error;
    bool m_wanted;
    bool m_paused;
    bool m_interrupted; // wait for the relay to acknowledge the pause
    bool m_started;      // enough audio arrived to start (or resume after an underrun)
    int m_streamEpoch;
    int m_failures;
    int m_lastBufferedMs;
    int m_floorMs;       // set by the app
    int m_startMs;       // current start threshold, >= m_floorMs
    int m_underruns;
    QTimer m_pumpTimer;
    QTimer m_retryTimer;
};

#endif
