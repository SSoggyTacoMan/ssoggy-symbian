#include "recorder.h"

#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QUrl>

namespace {
const int kMaxMs = 5 * 60 * 1000;  // the relay cuts at 5 minutes too
const int kMinMs = 700;            // shorter is almost always a mis-tap
}

Recorder::Recorder(QObject *parent)
    : QObject(parent), m_source(0), m_recorder(0), m_recording(false), m_duration(0)
{
}

Recorder::~Recorder()
{
    cancel();
}

bool Recorder::start()
{
    if (m_recording)
        return true;
    teardown();

    const QString dir = QDesktopServices::storageLocation(QDesktopServices::DataLocation) + QLatin1String("/rec");
    QDir().mkpath(dir);

    m_source = new QAudioCaptureSource(this);
    m_recorder = new QMediaRecorder(m_source, this);

    QAudioEncoderSettings audio;
    QString container;
    QString suffix;
    const QStringList codecs = m_recorder->supportedAudioCodecs();
    if (codecs.contains(QLatin1String("AMR"))) {
        audio.setCodec(QLatin1String("AMR"));
        container = QLatin1String("audio/amr");
        suffix = QLatin1String(".amr");
    } else if (codecs.contains(QLatin1String("AAC"))) {
        audio.setCodec(QLatin1String("AAC"));
        audio.setSampleRate(16000);
        audio.setChannelCount(1);
        audio.setBitRate(32000);  // speech: plenty, and the relay re-encodes to 24 kbit/s Opus anyway
        container = QLatin1String("audio/mp4");
        suffix = QLatin1String(".m4a");
    } else {
        suffix = QLatin1String(".wav");  // whatever the phone does by default
    }
    m_recorder->setEncodingSettings(audio, QVideoEncoderSettings(), container);

    m_path = dir + QLatin1String("/voice-") + QString::number(QDateTime::currentDateTime().toTime_t()) + suffix;
    QFile::remove(m_path);
    m_recorder->setOutputLocation(QUrl::fromLocalFile(m_path));

    connect(m_recorder, SIGNAL(durationChanged(qint64)), this, SLOT(onDuration(qint64)));
    connect(m_recorder, SIGNAL(error(QMediaRecorder::Error)), this, SLOT(onError()));

    m_duration = 0;
    emit durationChanged();
    m_recorder->record();
    if (m_recorder->error() != QMediaRecorder::NoError) {
        onError();
        return false;
    }
    m_recording = true;
    emit recordingChanged();
    return true;
}

QString Recorder::stop()
{
    if (!m_recording)
        return QString();
    m_recorder->stop();
    m_recording = false;
    emit recordingChanged();
    const QString path = m_path;
    const int ms = m_duration;
    teardown();
    if (ms < kMinMs || !QFileInfo(path).exists() || QFileInfo(path).size() == 0) {
        QFile::remove(path);
        if (ms < kMinMs)
            emit failed(tr("Hold on a little longer: that was too short to send."));
        return QString();
    }
    return path;
}

void Recorder::cancel()
{
    const bool was = m_recording;
    if (m_recorder)
        m_recorder->stop();
    m_recording = false;
    const QString path = m_path;
    teardown();
    QFile::remove(path);
    if (was)
        emit recordingChanged();
}

void Recorder::discard(const QString &path)
{
    // Only ever our own recordings.
    const QString dir = QDesktopServices::storageLocation(QDesktopServices::DataLocation) + QLatin1String("/rec/");
    if (QFileInfo(path).absoluteFilePath().startsWith(QFileInfo(dir).absoluteFilePath()))
        QFile::remove(path);
}

void Recorder::onDuration(qint64 ms)
{
    m_duration = int(ms);
    emit durationChanged();
    if (ms >= kMaxMs && m_recording) {
        // The recording used to stop here with nobody told, and the note was left behind unsent.
        const QString path = stop();
        if (!path.isEmpty())
            emit limitReached(path);
    }
}

void Recorder::onError()
{
    const QString why = m_recorder ? m_recorder->errorString() : QString();
    cancel();
    emit failed(why.isEmpty() ? tr("The microphone isn't available.") : why);
}

void Recorder::teardown()
{
    if (m_recorder) {
        m_recorder->disconnect(this);
        m_recorder->deleteLater();
        m_recorder = 0;
    }
    if (m_source) {
        m_source->deleteLater();
        m_source = 0;
    }
    m_path.clear();
}
