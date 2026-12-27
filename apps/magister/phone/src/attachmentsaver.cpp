#include "attachmentsaver.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImageReader>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QRegExp>
#include <QSize>
#include <QTimer>
#include <QUrl>

AttachmentSaver::AttachmentSaver(QNetworkAccessManager *manager, QObject *parent)
    : QObject(parent), m_idleMs(30000), m_manager(manager)
{
}

static QString safeName(const QString &fileName)
{
    QString name = QFileInfo(fileName).fileName();
    name.replace(QRegExp(QString::fromLatin1("[^A-Za-z0-9._ -]")), QString::fromLatin1("_"));
    while (name.startsWith(QLatin1Char('.')))
        name = name.mid(1);
    if (name.isEmpty())
        name = QString::fromLatin1("bijlage");
    if (name.length() > 80)
        name = name.right(80);      // the end keeps the extension
    return name;
}

// Decoding takes 4 bytes a pixel and the app's heap is 32 MB: 12 MB for one picture is the limit. Only the
// header is read here, and it decides what the file is, not its name.
static bool canShow(const QString &path)
{
    const QSize size = QImageReader(path).size();
    return size.isValid() && qint64(size.width()) * size.height() <= 3000000;
}

static QString downloadFolder()
{
#ifdef Q_OS_SYMBIAN
    // E: is the N8's mass memory; a phone without it (or with it handed to a computer over USB) has only C:.
    return QString::fromLatin1(QDir(QLatin1String("E:/")).exists() ? "E:/Symmagister" : "C:/Data/Symmagister");
#else
    return QDir::homePath() + QString::fromLatin1("/Symmagister");
#endif
}

// "name.pdf", or "name-1.pdf" and so on when that exists already.
static QString freePath(const QDir &dir, const QString &name)
{
    const QFileInfo info(name);
    const QString suffix = info.suffix().isEmpty() ? QString() : QString::fromLatin1(".") + info.suffix();
    QString path = dir.filePath(name);
    int n = 0;
    while (QFile::exists(path)) {
        ++n;
        path = dir.filePath(info.completeBaseName() + QString::fromLatin1("-") + QString::number(n) + suffix);
    }
    return path;
}

void AttachmentSaver::save(const QString &url, const QString &token, const QString &fileName)
{
    const QUrl target(url);
    if (!target.isValid() || (target.scheme() != QLatin1String("http") && target.scheme() != QLatin1String("https"))) {
        emit failed(QString::fromUtf8("Deze bijlage heeft geen geldig download-adres."));
        return;
    }
    QNetworkRequest request(target);
    request.setRawHeader("Authorization", QByteArray("Bearer ") + token.toUtf8());
    request.setRawHeader("Accept", "*/*");
    request.setRawHeader("Accept-Encoding", "identity");    // so that Content-Length counts the bytes we get
    QNetworkReply *reply = m_manager->get(request);
    Download download;
    download.name = safeName(fileName);
    download.file = 0;
    download.broken = false;
    download.idle = new QTimer(reply);
    download.idle->setSingleShot(true);
    connect(download.idle, SIGNAL(timeout()), this, SLOT(idle()));       // abort() is no slot in Qt 4
    download.idle->start(m_idleMs);
    m_downloads.insert(reply, download);
    connect(reply, SIGNAL(readyRead()), this, SLOT(readyRead()));
    connect(reply, SIGNAL(finished()), this, SLOT(finished()));
}

void AttachmentSaver::idle()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender()->parent());
    if (reply && m_downloads.contains(reply))
        reply->abort();             // finished() follows and reports it
}

// Append what has arrived to the .part file. False when the phone can't write it.
bool AttachmentSaver::store(QNetworkReply *reply, Download &download)
{
    if (reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() != 200)
        return true;
    if (!download.file) {
        const QString folder = downloadFolder();
        if (!QDir().mkpath(folder))
            return false;
        download.file = new QFile(freePath(QDir(folder), download.name + QString::fromLatin1(".part")), reply);
        if (!download.file->open(QIODevice::WriteOnly))
            return false;
    }
    const QByteArray data = reply->readAll();
    return download.file->write(data) == data.size();
}

void AttachmentSaver::readyRead()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply || !m_downloads.contains(reply))
        return;
    Download &download = m_downloads[reply];
    download.idle->start(m_idleMs);
    if (!download.broken && !store(reply, download)) {
        download.broken = true;
        reply->abort();             // finished() follows and reports it
    }
}

void AttachmentSaver::finished()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply || !m_downloads.contains(reply))
        return;
    Download download = m_downloads.take(reply);
    download.idle->stop();
    reply->deleteLater();

    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    const bool arrived = !download.broken && reply->error() == QNetworkReply::NoError && status == 200
                         && store(reply, download) && download.file;
    if (download.file)
        download.file->close();
    // Qt 4 can report a connection that was cut halfway as a success, so count what arrived. The relay
    // always says how long a file is.
    const QVariant length = reply->header(QNetworkRequest::ContentLengthHeader);
    if (arrived && (!length.isValid() || download.file->size() != length.toLongLong())) {
        download.file->remove();
        emit failed(QString::fromUtf8("Downloaden van de bijlage is mislukt."));
        return;
    }
    if (arrived) {
        const QString path = freePath(QFileInfo(*download.file).dir(), download.name);
        if (download.file->rename(path)) {
            emit saved(path, canShow(path));
            return;
        }
    }
    if (download.file)
        download.file->remove();
    if (status == 401)
        emit failed(QString::fromUtf8("Deze telefoon is niet meer gekoppeld."));
    else if (status == 413)
        emit failed(QString::fromUtf8("De bijlage is te groot."));
    else if (download.broken || (status == 200 && reply->error() == QNetworkReply::NoError))
        emit failed(QString::fromUtf8("Het bestand kon niet worden opgeslagen."));
    else
        emit failed(QString::fromUtf8("Downloaden van de bijlage is mislukt."));
}
