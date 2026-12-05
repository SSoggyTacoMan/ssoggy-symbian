#include "uploader.h"
#include "relay.h"

#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QFileInfo>
#include <QMap>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>
#include <QtConcurrentRun>

namespace {
const qint64 kVoiceMax = 2000000;   // same caps as the relay, so we fail fast on the phone
const qint64 kPhotoMax = 8000000;

QStringList photoRoots()
{
    QStringList roots;
#ifdef Q_OS_SYMBIAN
    // Mass memory, memory card, then phone memory: where the camera and downloads put pictures.
    roots << QLatin1String("E:/Images") << QLatin1String("F:/Images") << QLatin1String("C:/Data/Images");
#else
    roots << QDesktopServices::storageLocation(QDesktopServices::PicturesLocation);
#endif
    return roots;
}

QStringList scanPhotos(int max)
{
    QMap<qint64, QString> byTime;  // newest last; capped so a huge gallery stays cheap
    QStringList filters;
    filters << QLatin1String("*.jpg") << QLatin1String("*.jpeg") << QLatin1String("*.png")
            << QLatin1String("*.JPG") << QLatin1String("*.JPEG") << QLatin1String("*.PNG");
    foreach (const QString &root, photoRoots()) {
        if (!QDir(root).exists())
            continue;
        QDirIterator it(root, filters, QDir::Files, QDirIterator::Subdirectories);
        while (it.hasNext()) {
            it.next();
            const QFileInfo fi = it.fileInfo();
            if (fi.size() <= 0 || fi.size() > kPhotoMax * 3)
                continue;  // the relay shrinks big ones, but 24 MB+ is not a photo worth sending
            qint64 key = qint64(fi.lastModified().toTime_t()) * 1000;
            while (byTime.contains(key))
                ++key;
            byTime.insert(key, fi.absoluteFilePath());
            if (byTime.size() > max)
                byTime.erase(byTime.begin());
        }
    }
    QStringList out;
    QMapIterator<qint64, QString> i(byTime);
    i.toBack();
    while (i.hasPrevious())
        out << i.previous().value();
    return out;
}
}

Uploader::Uploader(Config *config, QObject *parent)
    : QObject(parent), m_config(config), m_nam(new RelayNam(this, false))
{
    connect(&m_scan, SIGNAL(finished()), this, SLOT(onScanned()));
}

QString Uploader::send(const QString &kind, const QString &path, const QString &chatId,
                       const QString &clientId, const QString &caption)
{
    if (busy(clientId))
        return QString();
    const bool voice = kind == QLatin1String("voice");
    if (!voice && kind != QLatin1String("photo"))
        return tr("Unknown attachment");
    const QString base = m_config->relayUrl();
    if (base.isEmpty())
        return tr("Not configured");

    const QString local = path.startsWith(QLatin1String("file:")) ? QUrl(path).toLocalFile() : path;
    QFile f(local);
    if (!f.open(QIODevice::ReadOnly))
        return tr("Can't read the file");
    if (f.size() > (voice ? kVoiceMax : kPhotoMax))
        return voice ? tr("Voice note too long") : tr("Photo too big (8 MB max)");
    const QByteArray data = f.readAll();
    f.close();

    QUrl url(base);
    url.setEncodedPath(url.encodedPath() + (voice ? "/messages/voice" : "/messages/photo"));
    url.addEncodedQueryItem("chat", QUrl::toPercentEncoding(chatId));
    url.addEncodedQueryItem("client_id", QUrl::toPercentEncoding(clientId));
    if (!voice && !caption.isEmpty())
        url.addEncodedQueryItem("caption", QUrl::toPercentEncoding(caption));

    QNetworkRequest req(url);
    req.setHeader(QNetworkRequest::ContentTypeHeader, QByteArray("application/octet-stream"));
    QNetworkReply *reply = m_nam->post(req, data);
    m_pending.insert(reply, clientId);
    connect(reply, SIGNAL(uploadProgress(qint64,qint64)), this, SLOT(onProgress(qint64,qint64)));
    connect(reply, SIGNAL(finished()), this, SLOT(onFinished()));
    return QString();
}

void Uploader::abort(const QString &clientId)
{
    QNetworkReply *reply = m_pending.key(clientId, 0);
    if (reply)
        reply->abort();  // finished() follows with status 0
}

bool Uploader::busy(const QString &clientId) const
{
    return m_pending.key(clientId, 0) != 0;
}

void Uploader::onProgress(qint64 sent, qint64 total)
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (reply && m_pending.contains(reply) && total > 0)
        emit progress(m_pending.value(reply), sent, total);
}

void Uploader::onFinished()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply)
        return;
    const QString id = m_pending.take(reply);
    reply->deleteLater();
    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    emit finished(id, status, QString::fromUtf8(reply->readAll()));
}

void Uploader::recentPhotos(int max)
{
    if (m_scan.isRunning())
        return;
    m_scan.setFuture(QtConcurrent::run(scanPhotos, qBound(1, max, 200)));
}

void Uploader::onScanned()
{
    QVariantList out;
    foreach (const QString &p, m_scan.result())
        out << QUrl::fromLocalFile(p).toString();
    emit photosReady(out);
}
