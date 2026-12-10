#ifndef RECORDER_H
#define RECORDER_H

#include <QObject>
#include <QString>
#include <qaudiocapturesource.h>
#include <qmediarecorder.h>

// The Belle SDK's Qt Mobility puts these classes in the global namespace, other builds in QtMobility.
// Declaring the namespace (empty if unused) lets one using-directive cover both.
namespace QtMobility {}
using namespace QtMobility;

// Records a voice note into the app's private folder. AMR when the phone offers it (small,
// what Symbian records natively), else AAC. The relay turns either into a WhatsApp voice note.
class Recorder : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool recording READ recording NOTIFY recordingChanged)
    Q_PROPERTY(int duration READ duration NOTIFY durationChanged)   // milliseconds

public:
    explicit Recorder(QObject *parent = 0);
    ~Recorder();

    bool recording() const { return m_recording; }
    int duration() const { return m_duration; }

    Q_INVOKABLE bool start();
    // Stops and returns the finished file's path ("" if nothing usable was recorded).
    Q_INVOKABLE QString stop();
    Q_INVOKABLE void cancel();
    Q_INVOKABLE void discard(const QString &path);

signals:
    void recordingChanged();
    void durationChanged();
    void failed(const QString &reason);
    // Stopped by itself at the 5-minute cap: PATH is the finished note, for QML to send or preview.
    void limitReached(const QString &path);

private slots:
    void onDuration(qint64 ms);
    void onError();

private:
    void teardown();

    QAudioCaptureSource *m_source;
    QMediaRecorder *m_recorder;
    QString m_path;
    bool m_recording;
    int m_duration;
};

#endif
