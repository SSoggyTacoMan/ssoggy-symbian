#include "native.h"

#include <QtCore/QBuffer>
#include <QtCore/QDateTime>
#include <QtCore/QFile>
#include <QtCore/QMutex>
#include <QtCore/QRegExp>
#include <QtCore/QThread>
#include <QtCore/QUrl>
#include <QtGui/QDesktopServices>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>

#include "photos.h"

#ifdef Q_OS_SYMBIAN
#include <akndiscreetpopup.h>
#include <coemain.h>
#include <e32base.h>
#include <random.h>
#include <w32std.h>

// Tapping a discreet popup brings this app (TARGET.UID3 in symbslack.pro) to the front.
static const TUid KAppUid = { 0xE51AC500 };

static TPtrC16 symbianText(const QString &s)
{
    return TPtrC16(reinterpret_cast<const TUint16 *>(s.utf16()), s.length());
}
#endif

// Read by the network manager (any thread): guarded by g_lock.
static QMutex g_lock;
static QString g_relayHost;
static int g_relayPort = -1;

// ---------------------------------------------------------------- randomness

static int osEntropy(void *, unsigned char *buf, size_t len)
{
#ifdef Q_OS_SYMBIAN
    TPtr8 ptr(buf, (TInt)len, (TInt)len);  // SecureRandomL fills up to the current length
    TRAPD(err, TRandom::SecureRandomL(ptr));
    // KErrNotSecure: the generator hasn't gathered enough entropy since boot. Refuse;
    // the caller falls back to a time-based boundary.
    return err == KErrNone ? 0 : -1;
#else
    QFile f(QLatin1String("/dev/urandom"));
    if (!f.open(QIODevice::ReadOnly))
        return -1;
    return f.read((char *)buf, (qint64)len) == (qint64)len ? 0 : -1;
#endif
}

bool Native::secureRandomBytes(int n, QByteArray *out)
{
    if (n < 0)
        return false;
    QByteArray bytes(n, '\0');
    if (osEntropy(0, (unsigned char *)bytes.data(), (size_t)n) != 0)
        return false;  // never guess: callers must fail the operation instead
    *out = bytes;
    return true;
}

// ---------------------------------------------------------------- relay host

Native::Native(QObject *parent)
    : QObject(parent), m_nam(0), m_nextHttp(0), m_gallery(0)
{
}

// A worker still running at exit: wait briefly (photo work is short), then let the
// OS end it with the process rather than destroy a running QThread.
static void retireThread(QThread *t)
{
    if (!t)
        return;
    t->disconnect();
    if (!t->wait(5000)) {
        t->setParent(0);
        return;
    }
    delete t;
}

Native::~Native()
{
    retireThread(m_gallery);
    m_gallery = 0;
    QHash<int, Upload>::iterator it;
    for (it = m_uploads.begin(); it != m_uploads.end(); ++it)
        retireThread(it.value().thread);
    m_uploads.clear();
}

void Native::setRelayUrl(const QString &url)
{
    QMutexLocker lock(&g_lock);
    const QUrl u(url);
    g_relayHost = url.isEmpty() ? QString() : u.host().toLower();
    g_relayPort = u.port(443);
}

bool Native::isRelayHost(const QString &host, int port)
{
    QMutexLocker lock(&g_lock);
    return !g_relayHost.isEmpty() && host.toLower() == g_relayHost && port == g_relayPort;
}

// ---------------------------------------------------------------- requests

static const qint64 HTTP_BODY_MAX = 1024 * 1024;  // the relay's answers here are small

int Native::nextId()
{
    if (++m_nextHttp <= 0)
        m_nextHttp = 1;
    return m_nextHttp;
}

void Native::httpAbort(int id)
{
    if (m_uploads.contains(id)) {
        // Still being prepared: keep the entry (the destructor must still wait for its
        // thread) and let photoPrepared() drop the result.
        m_uploads[id].aborted = true;
        return;
    }
    QPointer<QNetworkReply> reply = m_http.take(id);
    if (reply) {
        reply->disconnect(this);
        reply->abort();
        reply->deleteLater();
    }
}

void Native::httpFinished()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply)
        return;
    const int id = reply->property("symbslackHttpId").toInt();
    reply->deleteLater();
    if (!m_http.contains(id))
        return;  // aborted
    m_http.remove(id);
    const QVariant code = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute);
    const int status = code.isValid() ? code.toInt() : 0;
    const QByteArray raw = reply->read(HTTP_BODY_MAX);
    const QByteArray after = reply->rawHeader("Retry-After");
    const QString text = QString::fromUtf8(raw.constData(), raw.size());
    const QString retry = QString::fromLatin1(after.constData(), after.size());
    emit httpDone(id, status, text, retry);
}

// ---------------------------------------------------------------- photos

void Native::galleryScan(int max)
{
    if (m_gallery)
        return;  // one scan at a time; its galleryReady answers every caller
    m_gallery = new GalleryThread(qBound(1, max, 1000), this);
    connect(m_gallery, SIGNAL(finished()), this, SLOT(galleryDone()));
    m_gallery->start(QThread::LowPriority);
}

void Native::galleryDone()
{
    GalleryThread *t = m_gallery;
    m_gallery = 0;
    if (!t)
        return;
    const QStringList found = t->found;
    t->deleteLater();
    emit galleryReady(found);
}

// The relay's /upload over https: nothing else gets a file.
bool Native::uploadAllowed(const QUrl &u)
{
    if (u.scheme() != QLatin1String("https") || !u.userInfo().isEmpty() || u.hasQuery() || u.hasFragment())
        return false;
    return isRelayHost(u.host(), u.port(443)) && u.path().endsWith(QLatin1String("/upload"));
}

int Native::uploadPhoto(const QString &url, const QVariantMap &headers, const QVariantMap &fields,
                        const QString &fileField, const QString &path)
{
    if (!m_nam || !uploadAllowed(QUrl(url)))
        return 0;
    // Field names go into part headers: keep them to plain names like "thread_ts".
    const QRegExp name(QLatin1String("[A-Za-z0-9_\\[\\]]{1,32}"));
    if (!name.exactMatch(fileField))
        return 0;
    for (QVariantMap::const_iterator it = fields.constBegin(); it != fields.constEnd(); ++it)
        if (!name.exactMatch(it.key()))
            return 0;
    Upload up;
    up.url = url;
    up.headers = headers;
    up.fields = fields;
    up.fileField = fileField;
    up.thread = new PhotoPrepThread(path, this);
    const int id = nextId();
    up.thread->setProperty("symbslackHttpId", id);
    m_uploads.insert(id, up);
    connect(up.thread, SIGNAL(finished()), this, SLOT(photoPrepared()));
    up.thread->start(QThread::LowPriority);
    return id;
}

static QByteArray part(const QByteArray &boundary, const QString &name, const QByteArray &extraHeaders,
                       const QByteArray &data)
{
    QByteArray out("--");
    out += boundary;
    out += "\r\nContent-Disposition: form-data; name=\"";
    out += name.toLatin1();
    out += "\"";
    out += extraHeaders;
    out += "\r\n\r\n";
    out += data;
    out += "\r\n";
    return out;
}

void Native::photoPrepared()
{
    PhotoPrepThread *t = qobject_cast<PhotoPrepThread *>(sender());
    if (!t)
        return;
    const int id = t->property("symbslackHttpId").toInt();
    const QByteArray jpeg = t->jpeg;
    const QString error = t->error;
    t->deleteLater();
    if (!m_uploads.contains(id))
        return;
    const Upload up = m_uploads.take(id);
    if (up.aborted)
        return;  // cancelled while preparing
    if (jpeg.isEmpty()) {
        QString detail = error;
        detail.replace(QLatin1Char('"'), QLatin1Char('\''));
        emit httpDone(id, 0, QLatin1String("{\"error\":\"bad_photo\",\"detail\":\"") + detail + QLatin1String("\"}"),
                      QString());
        return;
    }
    QByteArray rnd;
    if (!secureRandomBytes(12, &rnd))
        rnd = QByteArray::number(QDateTime::currentDateTime().toTime_t()) + QByteArray::number(id);
    const QByteArray boundary = "symbslack-" + rnd.toHex();

    QByteArray body;
    for (QVariantMap::const_iterator it = up.fields.constBegin(); it != up.fields.constEnd(); ++it) {
        body += part(boundary, it.key(), QByteArray(), it.value().toString().toUtf8());
    }
    body += part(boundary, up.fileField, "; filename=\"photo.jpg\"\r\nContent-Type: image/jpeg", jpeg);
    body += "--" + boundary + "--\r\n";

    QNetworkRequest req((QUrl(up.url)));
    for (QVariantMap::const_iterator it = up.headers.constBegin(); it != up.headers.constEnd(); ++it) {
        const QByteArray key = it.key().toLatin1();
        if (key.toLower() == "content-type" || key.toLower() == "content-length")
            continue;
        req.setRawHeader(key, it.value().toString().toUtf8());
    }
    req.setHeader(QNetworkRequest::ContentTypeHeader, QByteArray("multipart/form-data; boundary=") + boundary);
    QNetworkReply *reply = m_nam->post(req, body);
    reply->setProperty("symbslackHttpId", id);
    m_http.insert(id, reply);
    connect(reply, SIGNAL(uploadProgress(qint64, qint64)), this, SLOT(uploadProgressed(qint64, qint64)));
    connect(reply, SIGNAL(finished()), this, SLOT(httpFinished()));
}

void Native::uploadProgressed(qint64 sent, qint64 total)
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply)
        return;
    const int id = reply->property("symbslackHttpId").toInt();
    if (m_http.contains(id) && total > 0)
        emit uploadProgress(id, (int)sent, (int)total);
}


// ---------------------------------------------------------------- background life

void Native::notify(const QString &title, const QString &text)
{
#ifdef Q_OS_SYMBIAN
    const QString t = title.left(60);
    const QString b = text.left(120);
    TRAP_IGNORE(CAknDiscreetPopup::ShowGlobalPopupL(
        symbianText(t), symbianText(b), KAknsIIDNone, KNullDesC, 0, 0,
        KAknDiscreetPopupDurationLong | KAknDiscreetPopupLightsOn, 0, NULL, KAppUid));
#else
    Q_UNUSED(title);
    Q_UNUSED(text);
#endif
}

void Native::minimize()
{
#ifdef Q_OS_SYMBIAN
    CCoeEnv::Static()->RootWin().SetOrdinalPosition(-1);
#endif
}

bool Native::openUrl(const QString &url)
{
    const QUrl u(url, QUrl::TolerantMode);
    const QString scheme = u.scheme().toLower();
    if (scheme != QLatin1String("http") && scheme != QLatin1String("https")
            && scheme != QLatin1String("mailto") && scheme != QLatin1String("tel"))
        return false;
    return QDesktopServices::openUrl(u);
}
