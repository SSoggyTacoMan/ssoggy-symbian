#include "pcmplayer.h"

#ifdef SYMSPOT_NO_PCM
// The safe test build leaves QtMultimedia.dll out (tools/symbuild.py --variant safe). This stand-in
// keeps the rest of the player compiling; ensureOutput() never creates one, so none of it runs.
class QAudioOutput : public QObject
{
public:
    int bufferSize() const { return 0; }
    int bytesFree() const { return 0; }
    int periodSize() const { return 0; }
    void setBufferSize(int) {}
    QIODevice *start() { return 0; }
    void stop() {}
    void suspend() {}
    void resume() {}
    QAudio::Error error() const { return QAudio::NoError; }
};
#else
#include <QAudioFormat>
#include <QAudioOutput>
#endif
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>

namespace {
const int kBytesPerSecond = 44100 * 2 * 2;
// Start (and resume after an underrun) once this much audio is buffered:
// by default 0.7 s, growing by kGrowMs per underrun up to kMaxStartMs.
const int kDefaultStartMs = 700;
const int kGrowMs = 750;
const int kMaxStartMs = 5000;
// Never hold more than this; the relay paces itself, so this is a safety net.
const int kMaxBytes = kBytesPerSecond * 12;            // 12 s
// Ask the device for roughly a quarter second of its own buffer.
const int kOutputBufferBytes = 32768;
const int kPumpMs = 20;
}

PcmPlayer::PcmPlayer(QNetworkAccessManager *nam, QObject *parent)
    : QObject(parent), m_nam(nam), m_reply(0), m_output(0), m_device(0), m_readPos(0),
      m_status(QLatin1String("stopped")), m_wanted(false), m_paused(false),
      m_interrupted(false), m_started(false),
      m_streamEpoch(-1), m_failures(0), m_lastBufferedMs(0),
      m_floorMs(kDefaultStartMs), m_startMs(kDefaultStartMs), m_underruns(0)
{
    m_pumpTimer.setInterval(kPumpMs);
    connect(&m_pumpTimer, SIGNAL(timeout()), this, SLOT(pump()));
    m_retryTimer.setSingleShot(true);
    connect(&m_retryTimer, SIGNAL(timeout()), this, SLOT(reconnect()));
}

PcmPlayer::~PcmPlayer()
{
    stop();
}

int PcmPlayer::bufferedMs() const
{
    qint64 bytes = available();
    if (m_output && m_device)
        bytes += qMax(0, m_output->bufferSize() - m_output->bytesFree());
    return int(bytes * 1000 / kBytesPerSecond);
}

void PcmPlayer::setStartBufferMs(int ms)
{
    ms = qBound(200, ms, kMaxStartMs);
    if (ms == m_floorMs)
        return;
    m_floorMs = ms;
    // Keep what underruns taught us, but never go below the new floor.
    m_startMs = m_underruns > 0 ? qMax(m_startMs, ms) : ms;
    emit bufferChanged();
}

void PcmPlayer::setStatus(const QString &status, const QString &error)
{
    if (status == m_status && error == m_error)
        return;
    m_status = status;
    m_error = error;
    emit statusChanged();
}

// --- control ----------------------------------------------------------------

void PcmPlayer::play(const QString &url)
{
    if (m_wanted && url == m_url && m_reply)
        return;
    m_url = url;
    if (!m_wanted) {
        m_wanted = true;
        emit activeChanged();
    }
    m_failures = 0;
    dropReply();
    connectStream();
}

void PcmPlayer::stop()
{
    bool was = m_wanted;
    m_wanted = false;
    m_interrupted = false;
    m_retryTimer.stop();
    m_pumpTimer.stop();
    dropReply();
    flush();
    if (m_output) {
        m_output->stop();
        delete m_output;
        m_output = 0;
        m_device = 0;
    }
    m_streamEpoch = -1;
    // A fresh start forgets how bad the last connection was.
    m_startMs = m_floorMs;
    m_underruns = 0;
    emit bufferChanged();
    setStatus(QLatin1String("stopped"));
    if (was)
        emit activeChanged();
}

void PcmPlayer::setPaused(bool paused)
{
    if (paused)
        m_interrupted = false;
    if (paused == m_paused)
        return;
    m_paused = paused;
    if (m_output && m_device) {
        if (paused)
            m_output->suspend();
        else
            m_output->resume();
    }
    if (m_wanted)
        setStatus(paused ? QLatin1String("paused")
                         : (m_started ? QLatin1String("playing") : QLatin1String("buffering")));
}

void PcmPlayer::expectEpoch(int epoch)
{
    // m_streamEpoch < 0: still connecting. The relay labels the stream with
    // the current epoch and ends it at the next one, so there's nothing to do.
    if (!m_wanted || m_streamEpoch < 0 || epoch <= m_streamEpoch)
        return;
    // Old audio: drop it now, and reconnect for the new epoch.
    flush();
    dropReply();
    connectStream();
}

// --- network ----------------------------------------------------------------

void PcmPlayer::connectStream()
{
    if (!m_wanted || m_url.isEmpty())
        return;
    QNetworkRequest request((QUrl(m_url)));
    request.setAttribute(QNetworkRequest::CacheLoadControlAttribute, QNetworkRequest::AlwaysNetwork);
    request.setAttribute(QNetworkRequest::CacheSaveControlAttribute, false);
    m_reply = m_nam->get(request);
    connect(m_reply, SIGNAL(metaDataChanged()), this, SLOT(onMetaData()));
    connect(m_reply, SIGNAL(readyRead()), this, SLOT(onReadyRead()));
    connect(m_reply, SIGNAL(finished()), this, SLOT(onFinished()));
    if (!m_started && !m_interrupted)
        setStatus(QLatin1String("connecting"));
}

void PcmPlayer::dropReply()
{
    if (!m_reply)
        return;
    QNetworkReply *reply = m_reply;
    m_reply = 0;
    reply->disconnect(this);
    reply->abort();
    reply->deleteLater();
}

void PcmPlayer::onMetaData()
{
    if (!m_reply)
        return;
    int status = m_reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    if (status != 200)
        return;  // handled in onFinished
    bool ok = false;
    int epoch = m_reply->rawHeader("X-Symspot-Epoch").toInt(&ok);
    if (ok && epoch != m_streamEpoch) {
        // A new epoch (skip or seek): what we buffered belongs to the old one.
        if (m_streamEpoch != -1)
            flush();
        m_streamEpoch = epoch;
        emit epochChanged();
    }
    m_failures = 0;
}

void PcmPlayer::onReadyRead()
{
    if (!m_reply)
        return;
    QByteArray data = m_reply->readAll();
    if (data.isEmpty())
        return;
    if (m_readPos > 256 * 1024) {
        m_buffer.remove(0, m_readPos);
        m_readPos = 0;
    }
    m_buffer.append(data);
    if (available() > kMaxBytes) {
        // Far behind (shouldn't happen): skip ahead rather than grow forever.
        int drop = available() - kMaxBytes;
        drop -= drop % 4;
        m_readPos += drop;
    }
    if (!m_pumpTimer.isActive())
        m_pumpTimer.start();
    pump();
}

void PcmPlayer::onFinished()
{
    QNetworkReply *reply = m_reply;
    if (!reply)
        return;
    m_reply = 0;
    int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    QNetworkReply::NetworkError error = reply->error();
    QString errorText = reply->errorString();
    reply->deleteLater();
    if (!m_wanted)
        return;
    if (status == 401) {
        setStatus(QLatin1String("error"), QLatin1String("This phone isn't paired with the relay."));
        return;
    }
    if (error == QNetworkReply::NoError && status == 200) {
        // The relay ended the stream: a new epoch. Reconnect straight away.
        m_retryTimer.start(50);
        return;
    }
    ++m_failures;
    int delay = qMin(5000, 300 * (1 << qMin(m_failures, 4)));
    if (m_failures >= 3 && available() == 0)
        setStatus(QLatin1String("error"), errorText);
    m_retryTimer.start(delay);
}

void PcmPlayer::reconnect()
{
    if (m_wanted && !m_reply)
        connectStream();
}

// --- audio --------------------------------------------------------------------

bool PcmPlayer::ensureOutput()
{
    if (m_output && m_device)
        return true;
#ifdef SYMSPOT_NO_PCM
    // A test build without QtMultimedia (tools/symbuild.py --variant safe): MP3 only.
    setStatus(QLatin1String("error"), QLatin1String("This test build plays MP3 only. Choose MP3 in Settings."));
    return false;
#else
    if (!m_output) {
        QAudioFormat format;
        format.setFrequency(44100);
        format.setChannels(2);
        format.setSampleSize(16);
        format.setCodec(QLatin1String("audio/pcm"));
        format.setByteOrder(QAudioFormat::LittleEndian);
        format.setSampleType(QAudioFormat::SignedInt);
        m_output = new QAudioOutput(format, this);
        m_output->setBufferSize(kOutputBufferBytes);
        connect(m_output, SIGNAL(stateChanged(QAudio::State)), this, SLOT(onAudioState(QAudio::State)));
    }
    QIODevice *device = m_output->start();
    // start() can emit stateChanged before returning.
    if (m_interrupted)
        return false;
    m_device = device;
    if (!m_device) {
        setStatus(QLatin1String("error"), QLatin1String("The phone's audio output didn't start."));
        return false;
    }
    if (m_paused)
        m_output->suspend();
    return true;
#endif
}

void PcmPlayer::flush()
{
    m_buffer.clear();
    m_readPos = 0;
    m_started = false;
    if (m_output && m_device) {
        // Restart the output so its own buffer is dropped too.
        m_output->stop();
        m_device = 0;
    }
    if (m_wanted && !m_paused && !m_interrupted)
        setStatus(QLatin1String("buffering"));
}

void PcmPlayer::pump()
{
    if (!m_wanted)
        return;
    if (m_paused || m_interrupted)
        goto report;
    if (!m_started) {
        if (available() < qint64(m_startMs) * kBytesPerSecond / 1000)
            goto report;
        if (!ensureOutput())
            return;
        m_started = true;
        setStatus(QLatin1String("playing"));
    }
    if (!m_paused && !m_interrupted && m_device) {
        int period = qMax(m_output->periodSize(), 4096);
        while (m_device && !m_paused && !m_interrupted
               && m_output->bytesFree() >= period && available() >= period) {
            qint64 written = m_device->write(m_buffer.constData() + m_readPos, period);
            if (written <= 0)
                break;
            m_readPos += int(written);
        }
        if (!m_device || m_paused || m_interrupted)
            goto report;
        // Underrun: nothing left and the device has (nearly) played it all.
        if (available() < period && m_output->bytesFree() >= m_output->bufferSize() - period) {
            if (available() == 0 && !m_reply)
                m_pumpTimer.stop();
            if (m_reply) {
                // Ran dry while the stream is still open: the network was
                // slower than playback. Gather more before going on.
                ++m_underruns;
                m_startMs = qMin(kMaxStartMs, m_startMs + kGrowMs);
                emit bufferChanged();
            }
            m_started = false;
            setStatus(QLatin1String("buffering"));
        }
    }
report:
    int ms = bufferedMs();
    if (qAbs(ms - m_lastBufferedMs) >= 100) {
        m_lastBufferedMs = ms;
        emit bufferChanged();
    }
}

void PcmPlayer::onAudioState(QAudio::State state)
{
    if (state == QAudio::StoppedState && m_output && m_output->error() != QAudio::NoError
        && m_output->error() != QAudio::UnderrunError) {
        // Another app took the audio device (a call or an alarm).
        // Stale playing reports must not reopen it before the pause arrives.
        m_device = 0;
        m_started = false;
        if (m_wanted && !m_paused && !m_interrupted) {
            m_interrupted = true;
            setStatus(QLatin1String("paused"));
            emit interrupted();
        }
    }
}
