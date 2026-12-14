#include "audiocache.h"
#include "relay.h"

#include <QCryptographicHash>
#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>

AudioCache::AudioCache(Config *config, QObject *parent)
    : QObject(parent), m_config(config), m_nam(new RelayNam(this, false))
{
    m_dir = QDesktopServices::storageLocation(QDesktopServices::DataLocation) + QLatin1String("/audio");
    QDir().mkpath(m_dir);
    prune();
}

QString AudioCache::pathFor(const QString &messageId) const
{
    const QByteArray h = QCryptographicHash::hash(messageId.toUtf8(), QCryptographicHash::Sha1).toHex();  // NOSONAR: cache filename only, not security
    return m_dir + QLatin1Char('/') + QString::fromLatin1(h) + QLatin1String(".m4a");
}

QString AudioCache::cached(const QString &messageId) const
{
    const QString p = pathFor(messageId);
    return QFile::exists(p) ? QUrl::fromLocalFile(p).toString() : QString();
}

bool AudioCache::busy(const QString &messageId) const
{
    return m_pending.values().contains(messageId);
}

void AudioCache::fetch(const QString &messageId)
{
    const QString have = cached(messageId);
    if (!have.isEmpty()) {
        emit ready(messageId, have);
        return;
    }
    if (busy(messageId))
        return;
    const QString base = m_config->relayUrl();
    if (base.isEmpty()) {
        emit failed(messageId, tr("Not configured"));
        return;
    }
    QUrl url(base);
    url.setEncodedPath(url.encodedPath() + "/media/" + QUrl::toPercentEncoding(messageId) + "/audio");
    QNetworkReply *reply = m_nam->get(QNetworkRequest(url));
    m_pending.insert(reply, messageId);
    connect(reply, SIGNAL(finished()), this, SLOT(finished()));
}

void AudioCache::finished()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply)
        return;
    const QString id = m_pending.take(reply);
    reply->deleteLater();
    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    if (reply->error() != QNetworkReply::NoError || status != 200) {
        QString reason = tr("Download failed");
        if (status == 415)
            reason = tr("Can't convert this audio");
        else if (status == 410)
            reason = tr("Expired: open it on your main phone");
        emit failed(id, reason);
        return;
    }
    const QString path = pathFor(id);
    QFile f(path + QLatin1String(".part"));
    if (!f.open(QIODevice::WriteOnly)) {
        emit failed(id, tr("Phone storage full?"));
        return;
    }
    f.write(reply->readAll());
    f.close();
    QFile::remove(path);
    f.rename(path);
    emit ready(id, QUrl::fromLocalFile(path).toString());
}

void AudioCache::prune()
{
    // Keep the folder small: drop voice notes not played for two weeks.
    const QDateTime cutoff = QDateTime::currentDateTime().addDays(-14);
    foreach (const QFileInfo &fi, QDir(m_dir).entryInfoList(QDir::Files)) {
        if (fi.lastModified() < cutoff || fi.fileName().endsWith(QLatin1String(".part")))
            QFile::remove(fi.absoluteFilePath());
    }
}

void AudioCache::clear()
{
    foreach (const QFileInfo &fi, QDir(m_dir).entryInfoList(QDir::Files))
        QFile::remove(fi.absoluteFilePath());
}
