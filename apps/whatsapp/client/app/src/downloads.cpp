#include "downloads.h"
#include "filepolicy.h"
#include "relay.h"

#include <QCryptographicHash>
#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QSettings>
#include <QUrl>

static const int kMaxRemembered = 200;

Downloads::Downloads(Config *config, QObject *parent)
    : QObject(parent), m_config(config), m_nam(new RelayNam(this, false))
{
}

QString Downloads::folder(const QString &kind) const
{
    const QString sub = kind == QLatin1String("video") ? QLatin1String("Videos")
                      : kind == QLatin1String("image") ? QLatin1String("Images") : QLatin1String("Downloads");
#ifdef Q_OS_SYMBIAN
    // The memory card when there is one: C: is small on an N8 and fills up with the system's own files.
    const QString root = QDir(QLatin1String("E:/")).exists() ? QLatin1String("E:/") : QLatin1String("C:/Data/");
    return root + sub + QLatin1String("/Symchat");
#else
    return QDesktopServices::storageLocation(QDesktopServices::DocumentsLocation) + QLatin1Char('/') + sub
           + QLatin1String("/Symchat");
#endif
}

QString Downloads::safeName(const QString &name)
{
    QString base = name;
    base.replace(QLatin1Char('\\'), QLatin1Char('/'));
    base = base.section(QLatin1Char('/'), -1);
    QString out;
    for (int i = 0; i < base.size(); ++i) {
        const QChar c = base.at(i);
        out += (c.unicode() < 32 || QString::fromLatin1("\\/:*?\"<>|").contains(c)) ? QChar('_') : c;
    }
    out = out.trimmed();
    while (out.endsWith(QLatin1Char('.')) || out.endsWith(QLatin1Char(' ')))
        out.chop(1);
    while (out.startsWith(QLatin1Char('.')))
        out.remove(0, 1);
    if (out.size() > 80) {
        const int dot = out.lastIndexOf(QLatin1Char('.'));
        const QString ext = dot > 0 && out.size() - dot <= 9 ? out.mid(dot) : QString();
        out = out.left(80 - ext.size()) + ext;
    }
    return out.isEmpty() ? QString::fromLatin1("file") : out;
}

bool Downloads::openableName(const QString &name)
{
    const int dot = name.lastIndexOf(QLatin1Char('.'));
    if (dot <= 0)
        return false;
    return belle::openableExtension(name.mid(dot + 1).toLatin1().constData());
}

bool Downloads::contentOk(const QString &path)
{
    const QString name = QFileInfo(path).fileName();
    const int dot = name.lastIndexOf(QLatin1Char('.'));
    if (dot <= 0)
        return false;
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        return false;
    const QByteArray head = f.read(4096);
    return belle::contentMatches(name.mid(dot + 1).toLatin1().constData(),
                                 reinterpret_cast<const unsigned char *>(head.constData()), size_t(head.size()));
}

QString Downloads::uniquePath(const QString &dir, const QString &name) const
{
    QString path = dir + QLatin1Char('/') + name;
    if (!QFile::exists(path))
        return path;
    const int dot = name.lastIndexOf(QLatin1Char('.'));
    const QString stem = dot > 0 ? name.left(dot) : name;
    const QString ext = dot > 0 ? name.mid(dot) : QString();
    for (int n = 2; n < 100; ++n) {
        path = dir + QLatin1Char('/') + stem + QString::fromLatin1(" (%1)").arg(n) + ext;
        if (!QFile::exists(path))
            return path;
    }
    return dir + QLatin1Char('/') + stem + QLatin1Char('-')
           + QString::number(QDateTime::currentMSecsSinceEpoch()) + ext;
}

static QString keyFor(const QString &messageId)
{
    return QLatin1String("downloads/")
           + QString::fromLatin1(QCryptographicHash::hash(messageId.toUtf8(), QCryptographicHash::Sha1).toHex());  // NOSONAR: cache filename only, not security
}

QString Downloads::saved(const QString &messageId) const
{
    QSettings s;
    const QString path = s.value(keyFor(messageId)).toString();
    return !path.isEmpty() && QFile::exists(path) ? QUrl::fromLocalFile(path).toString() : QString();
}

void Downloads::remember(const QString &messageId, const QString &path)
{
    QSettings s;
    s.beginGroup(QLatin1String("downloads"));
    if (s.childKeys().size() >= kMaxRemembered)
        s.remove(s.childKeys().first());   // forget the record only; the file stays where the user can see it
    s.endGroup();
    s.setValue(keyFor(messageId), path);
}

bool Downloads::busy(const QString &messageId) const
{
    foreach (const Job &j, m_jobs)
        if (j.id == messageId)
            return true;
    return false;
}

void Downloads::fetch(const QString &messageId, const QString &kind, const QString &name)
{
    const QString have = saved(messageId);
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
    const bool video = kind == QLatin1String("video");
    const bool image = kind == QLatin1String("image");
    const QString dir = folder(kind);
    if (!QDir().mkpath(dir)) {
        emit failed(messageId, tr("Can't write to %1").arg(QDir::toNativeSeparators(dir)));
        return;
    }
    QString fileName;
    const QString hashName = QString::fromLatin1(QCryptographicHash::hash(messageId.toUtf8(), QCryptographicHash::Sha1)  // NOSONAR: cache filename only, not security
                                                 .toHex().left(16));
    if (video)
        fileName = hashName + QLatin1String(".mp4");
    else if (image)
        fileName = QLatin1String("Symchat-") + hashName + QLatin1String(".jpg");
    else
        fileName = safeName(name);
    if (!openableName(fileName))
        fileName += QLatin1String(".download");   // the phone won't take it for an installer or a script
    const QString path = uniquePath(dir, fileName);
    QFile *file = new QFile(path + QLatin1String(".part"), this);
    if (!file->open(QIODevice::WriteOnly)) {
        delete file;
        emit failed(messageId, tr("Phone storage full?"));
        return;
    }
    QUrl url(base);
    url.setEncodedPath(url.encodedPath() + "/media/" + QUrl::toPercentEncoding(messageId)
                       + (video ? "/video" : image ? "" : "/file"));
    if (image)
        url.addEncodedQueryItem("w", "1280");
    QNetworkReply *reply = m_nam->get(QNetworkRequest(url));
    Job job;
    job.id = messageId;
    job.path = path;
    job.file = file;
    m_jobs.insert(reply, job);
    connect(reply, SIGNAL(readyRead()), this, SLOT(readyRead()));
    connect(reply, SIGNAL(downloadProgress(qint64, qint64)), this, SLOT(onProgress(qint64, qint64)));
    connect(reply, SIGNAL(finished()), this, SLOT(finished()));
    emit progress(messageId, 0.0);
}

void Downloads::readyRead()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply || !m_jobs.contains(reply))
        return;
    if (reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() != 200)
        return;  // an error body is not the file
    Job &job = m_jobs[reply];
    const QByteArray chunk = reply->readAll();
    if (job.file->write(chunk) != chunk.size())
        reply->abort();   // card full: finished() reports it
}

void Downloads::onProgress(qint64 done, qint64 total)
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (reply && m_jobs.contains(reply) && total > 0)
        emit progress(m_jobs.value(reply).id, double(done) / double(total));
}

void Downloads::finished()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply || !m_jobs.contains(reply))
        return;
    Job job = m_jobs.take(reply);
    reply->deleteLater();
    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    const bool ok = reply->error() == QNetworkReply::NoError && status == 200;
    if (ok)
        job.file->write(reply->readAll());
    const bool written = job.file->error() == QFile::NoError;
    job.file->close();
    const QString part = job.file->fileName();
    job.file->deleteLater();
    if (!ok || !written) {
        QFile::remove(part);
        QString reason;
        if (reply->error() == QNetworkReply::OperationCanceledError && written) {
            emit failed(job.id, QString());  // cancelled on purpose: the bubble resets, says nothing
            return;
        }
        if (!written)
            reason = tr("Phone storage full?");
        else if (status == 413)
            reason = tr("Too big for this phone. Open it on your main phone.");
        else if (status == 415)
            reason = tr("This phone can't play that video");
        else if (status == 404)
            reason = tr("Not available any more");
        else if (status == 410)
            reason = tr("Expired: open it on your main phone");
        else
            reason = tr("Download failed");
        emit failed(job.id, reason);
        return;
    }
    QFile::remove(job.path);
    if (!QFile::rename(part, job.path)) {
        QFile::remove(part);
        emit failed(job.id, tr("Phone storage full?"));
        return;
    }
    QString finalPath = job.path;
    if (openableName(QFileInfo(finalPath).fileName()) && !contentOk(finalPath)) {
        // not what its name says (an installer called menu.pdf): keep it, under a name nothing opens
        const QString renamed = uniquePath(QFileInfo(finalPath).absolutePath(),
                                           QFileInfo(finalPath).fileName() + QLatin1String(".download"));
        if (QFile::rename(finalPath, renamed))
            finalPath = renamed;
    }
    remember(job.id, finalPath);
    emit ready(job.id, QUrl::fromLocalFile(finalPath).toString());
}

void Downloads::cancel(const QString &messageId)
{
    QHash<QNetworkReply *, Job>::iterator it = m_jobs.begin();
    for (; it != m_jobs.end(); ++it) {
        if (it.value().id == messageId) {
            it.key()->abort();
            return;
        }
    }
}

bool Downloads::isRemembered(const QString &path) const
{
    const QString want = QDir::cleanPath(QFileInfo(path).absoluteFilePath());
    QSettings s;
    s.beginGroup(QLatin1String("downloads"));
    foreach (const QString &k, s.childKeys()) {
        if (QDir::cleanPath(QFileInfo(s.value(k).toString()).absoluteFilePath())
                .compare(want, Qt::CaseInsensitive) == 0)   // Symbian's file system ignores case
            return true;
    }
    return false;
}

bool Downloads::canOpen(const QString &url) const
{
    const QUrl u(url);
    if (u.scheme() != QLatin1String("file"))
        return false;   // never a link from a message
    const QString path = u.toLocalFile();
    return QFile::exists(path) && openableName(QFileInfo(path).fileName()) && isRemembered(path) && contentOk(path);
}

bool Downloads::open(const QString &url)
{
    if (!canOpen(url))
        return false;   // only viewable files this class saved itself
    return QDesktopServices::openUrl(QUrl(url));
}
