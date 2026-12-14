#include "fetcher.h"
#include "config.h"
#include "device.h"
#include "ed25519.h"
#include "version.h"

#include <QtCore/QCryptographicHash>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QMetaObject>
#include <QtCore/QRegExp>
#include <QtCore/QTimerEvent>
#include <QtCore/QUrl>
#include <QtNetwork/QNetworkRequest>
#include <QtNetwork/QSslCertificate>
#include <QtNetwork/QSslConfiguration>

namespace {

const int MaxTextBytes = 256 * 1024;          // catalog.json is a few KB; refuse anything silly
const int MaxSigBytes = 1024;                  // catalog.json.sig is 129 bytes
const int MaxDownloadBytes = 16 * 1024 * 1024; // the biggest .sis today is about 400 KB
const int MaxRedirects = 5;
const int IdleTimeoutMs = 30 * 1000;
const int TickMs = 5 * 1000;

bool isRedirect(int status)
{
    return status == 301 || status == 302 || status == 303 || status == 307 || status == 308;
}

// What QML may ask for. Names only: letters, digits, dot, dash, underscore.
bool validName(const QString &file, bool isDownload)
{
    static const QRegExp name(QLatin1String("[A-Za-z0-9][A-Za-z0-9._-]{0,63}"));
    if (!name.exactMatch(file))
        return false;
    const QString lower = file.toLower();
    if (isDownload)
        return lower.endsWith(QLatin1String(".sis")) || lower.endsWith(QLatin1String(".sisx"));
    return lower == QLatin1String("catalog.json") || lower == QLatin1String("catalog.json.sig");
}

// Set once a catalog with a good signature has arrived; from then on an unsigned one is refused even
// during the rollout (STORE_ACCEPT_UNSIGNED_CATALOG), so stripping the signature stops working.
const char SignatureSeenKey[] = "sig/seen";

}

Fetcher::Fetcher(Config *config, QObject *parent)
    : QObject(parent)
    , m_config(config)
    , m_nam(new QNetworkAccessManager(this))
    , m_nextId(1)
    , m_ticker(0)
{
    connect(m_nam, SIGNAL(sslErrors(QNetworkReply *, QList<QSslError>)),
            this, SLOT(onSslErrors(QNetworkReply *, QList<QSslError>)));
    m_ticker = startTimer(TickMs);
}

Fetcher::~Fetcher()
{
    const QList<Job *> jobs = m_jobs.values();
    for (int i = 0; i < jobs.size(); ++i)
        release(jobs.at(i), true);
}

QString Fetcher::mode() const
{
    if (m_config->get(QLatin1String("mode"), QLatin1String("direct")) == QLatin1String("relay")
        && !relayHost().isEmpty())
        return QLatin1String("relay");
    return QLatin1String("direct");
}

QString Fetcher::relayHost() const
{
    return m_config->get(QLatin1String("relayHost")).trimmed().toLower();
}

int Fetcher::relayPort() const
{
    const int p = m_config->get(QLatin1String("relayPort"), QString::number(STORE_DEFAULT_RELAY_PORT)).toInt();
    return (p > 0 && p < 65536) ? p : STORE_DEFAULT_RELAY_PORT;
}

QString Fetcher::pinKey() const
{
    return QLatin1String("pin/") + relayHost() + QLatin1Char('_') + QString::number(relayPort());
}

QString Fetcher::pinnedFingerprint() const
{
    const QString raw = m_config->get(pinKey());
    QString out;
    for (int i = 0; i + 1 < raw.size(); i += 2) {
        if (!out.isEmpty())
            out += QLatin1Char(':');
        out += raw.mid(i, 2).toUpper();
    }
    return out;
}

void Fetcher::resetPin()
{
    m_config->remove(pinKey());
}

// ---------------------------------------------------------------- starting jobs

int Fetcher::fetchText(const QString &file)
{
    return startJob(file, false, 0, QString());
}

int Fetcher::download(const QString &file, int size, const QString &sha256)
{
    return startJob(file, true, size, sha256.toLower());
}

int Fetcher::startJob(const QString &file, bool isDownload, int size, const QString &sha)
{
    const int id = m_nextId++;
    QString problem;
    if (!validName(file, isDownload))
        problem = QString::fromLatin1("Bad file name");
    else if (isDownload && (size <= 0 || size > MaxDownloadBytes))
        problem = QString::fromLatin1("The catalog gives a bad size for %1").arg(file);
    else if (isDownload && !QRegExp(QLatin1String("[0-9a-f]{64}")).exactMatch(sha))
        problem = QString::fromLatin1("The catalog gives no checksum for %1").arg(file);
    if (!problem.isEmpty()) {
        if (isDownload)
            QMetaObject::invokeMethod(this, "downloadDone", Qt::QueuedConnection, Q_ARG(int, id),
                                      Q_ARG(bool, false), Q_ARG(QString, QString()), Q_ARG(QString, problem));
        else
            QMetaObject::invokeMethod(this, "textDone", Qt::QueuedConnection, Q_ARG(int, id),
                                      Q_ARG(int, 0), Q_ARG(QString, problem));
        return id;
    }

    Job *job = new Job;
    job->id = id;
    job->isDownload = isDownload;
    job->relay = (mode() == QLatin1String("relay"));
    job->file = file;
    job->expectedSize = size;
    job->expectedSha = sha;
    if (isDownload) {
        const QString part = Device::downloadDir() + QLatin1Char('/') + file + QLatin1String(".part");
        job->out = new QFile(part);
        if (!job->out->open(QIODevice::WriteOnly | QIODevice::Truncate)) {
            const QString err = QString::fromLatin1("Cannot write to %1").arg(QDir::toNativeSeparators(part));
            delete job->out;
            delete job;
            QMetaObject::invokeMethod(this, "downloadDone", Qt::QueuedConnection, Q_ARG(int, id),
                                      Q_ARG(bool, false), Q_ARG(QString, QString()), Q_ARG(QString, err));
            return id;
        }
    }
    m_jobs.insert(id, job);
    begin(job, urlFor(job));
    return id;
}

QUrl Fetcher::urlFor(const Job *job) const
{
    if (job->relay) {
        QUrl u;
        u.setScheme(QLatin1String("https"));
        u.setHost(relayHost());
        u.setPort(relayPort());
        u.setPath(QLatin1String("/store/") + job->file);
        return u;
    }
    return QUrl(QLatin1String("https://github.com/") + QLatin1String(STORE_REPO)
                + QLatin1String("/releases/latest/download/") + job->file);
}

// The only hosts a job may talk to, on the first request and on every redirect.
bool Fetcher::allowed(const Job *job, const QUrl &url) const
{
    if (url.scheme() != QLatin1String("https") || !url.userInfo().isEmpty())
        return false;
    const QString host = url.host().toLower();
    if (job->relay)
        return host == relayHost() && url.port(443) == relayPort();
    if (url.port(443) != 443)
        return false;
    return host == QLatin1String("github.com") || host.endsWith(QLatin1String(".githubusercontent.com"));
}

void Fetcher::begin(Job *job, const QUrl &url)
{
    QNetworkRequest req(url);
    req.setRawHeader("User-Agent", "Symstore/" STORE_VERSION);
    if (job->relay) {
        const QString key = m_config->get(QLatin1String("relayKey")).trimmed();
        if (!key.isEmpty())
            req.setRawHeader("X-Relay-Key", key.toUtf8());
    }
    job->activity.start();
    job->reply = m_nam->get(req);
    job->reply->setProperty("symstoreJob", job->id);
    connect(job->reply, SIGNAL(readyRead()), this, SLOT(onReadyRead()));
    connect(job->reply, SIGNAL(finished()), this, SLOT(onFinished()));
}

Fetcher::Job *Fetcher::jobOf(QObject *reply) const
{
    return reply ? m_jobs.value(reply->property("symstoreJob").toInt(), 0) : 0;
}

void Fetcher::cancel(int id)
{
    Job *job = m_jobs.value(id, 0);
    if (job)
        release(job, true);
}

// ---------------------------------------------------------------- progress

void Fetcher::onReadyRead()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    Job *job = jobOf(reply);
    if (!job)
        return;
    job->activity.start();
    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    if (status != 200) {
        // A redirect or an error page: its body is not the file. Drop it (bounded).
        reply->read(64 * 1024);
        return;
    }
    const QByteArray chunk = reply->readAll();
    job->received += chunk.size();
    if (job->isDownload) {
        if (job->received > job->expectedSize) {
            fail(job, QString::fromLatin1("The server sent more than the catalog says (%1 bytes)").arg(job->expectedSize));
            return;
        }
        job->hash.update(chunk.constData(), size_t(chunk.size()));
        if (job->out->write(chunk) != chunk.size()) {
            fail(job, QString::fromLatin1("Out of space on the phone"));
            return;
        }
        emit progress(job->id, job->received, job->expectedSize);
    } else {
        if (job->received > (job->sigPhase ? MaxSigBytes : MaxTextBytes)) {
            fail(job, job->sigPhase ? QString::fromLatin1("The catalog's signature file is too big")
                                    : QString::fromLatin1("The catalog is too big"));
            return;
        }
        job->text.append(chunk);
    }
}

void Fetcher::timerEvent(QTimerEvent *event)
{
    if (event->timerId() != m_ticker) {
        QObject::timerEvent(event);
        return;
    }
    const QList<Job *> jobs = m_jobs.values();
    for (int i = 0; i < jobs.size(); ++i) {
        if (jobs.at(i)->activity.elapsed() > IdleTimeoutMs)
            fail(jobs.at(i), QString::fromLatin1("The server stopped answering"));
    }
}

// ---------------------------------------------------------------- the end of a request

void Fetcher::onFinished()
{
    QNetworkReply *reply = qobject_cast<QNetworkReply *>(sender());
    Job *job = jobOf(reply);
    if (!job)
        return;
    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();

    if (isRedirect(status)) {
        const QUrl target = reply->url().resolved(reply->attribute(QNetworkRequest::RedirectionTargetAttribute).toUrl());
        if (++job->redirects > MaxRedirects || !target.isValid() || !allowed(job, target)) {
            fail(job, QString::fromLatin1("Redirected somewhere not allowed (%1)").arg(target.host()));
            return;
        }
        // Start over on the new address; nothing from the redirect response was kept.
        reply->disconnect(this);
        reply->deleteLater();
        job->reply = 0;
        job->received = 0;
        job->text.clear();
        job->hash.reset();
        if (job->out && (!job->out->seek(0) || !job->out->resize(0))) {
            fail(job, QString::fromLatin1("Cannot write to the phone"));
            return;
        }
        begin(job, target);
        return;
    }

    if (reply->error() != QNetworkReply::NoError || status != 200) {
        // Only "there is no signature file" may go on to the rollout rule; any other failure fails.
        if (job->sigPhase && status == 404) {
            finishCatalog(job, 0);
            return;
        }
        fail(job, describe(job, reply));
        return;
    }
    // Anything still buffered when the transfer ended.
    if (reply->bytesAvailable() > 0)
        onReadyRead();
    if (!m_jobs.contains(job->id))
        return;

    if (!job->isDownload && job->sigPhase) {
        const QByteArray sigFile = job->text;
        finishCatalog(job, &sigFile);
        return;
    }
    if (!job->isDownload && job->file == QLatin1String("catalog.json")) {
        startSignature(job);
        return;
    }
    if (!job->isDownload) {
        const int id = job->id;
        const QString text = QString::fromUtf8(job->text.constData(), job->text.size());
        release(job, false);
        emit textDone(id, 200, text);
        return;
    }
    succeedDownload(job);
}

void Fetcher::succeedDownload(Job *job)
{
    const int id = job->id;
    if (job->received != job->expectedSize) {
        fail(job, QString::fromLatin1("The download is incomplete (%1 of %2 bytes)").arg(job->received).arg(job->expectedSize));
        return;
    }
    char hex[65];
    job->hash.finalHex(hex);
    if (QString::fromLatin1(hex) != job->expectedSha) {
        fail(job, QString::fromLatin1("Checksum mismatch: the file is not the one the catalog lists. Not installing it."));
        return;
    }
    const QString part = job->out->fileName();
    job->out->close();
    delete job->out;
    job->out = 0;
    const QString target = Device::downloadDir() + QLatin1Char('/') + job->file;
    QFile::remove(target);
    if (!QFile::rename(part, target)) {
        fail(job, QString::fromLatin1("Cannot save %1").arg(job->file));
        QFile::remove(part);
        return;
    }
    release(job, false);
    emit downloadDone(id, true, target, QString());
}

// catalog.json is in; fetch catalog.json.sig the same way (same mode, same host rules, same pin).
void Fetcher::startSignature(Job *job)
{
    job->reply->disconnect(this);
    job->reply->deleteLater();
    job->reply = 0;
    job->catalog = job->text;
    job->text.clear();
    job->received = 0;
    job->redirects = 0;
    job->sigPhase = true;
    job->file = QLatin1String("catalog.json.sig");
    begin(job, urlFor(job));
}

// The catalog's bytes exactly as they arrived are what was signed, so they are checked before any
// decoding. sigFile is 0 when the server has no catalog.json.sig (404).
void Fetcher::finishCatalog(Job *job, const QByteArray *sigFile)
{
    static const unsigned char publicKey[32] = STORE_CATALOG_PUBLIC_KEY;
    QString signature;
    if (sigFile) {
        if (!verifyCatalogSignature(job->catalog.constData(), size_t(job->catalog.size()),
                                    sigFile->constData(), size_t(sigFile->size()), publicKey)) {
            fail(job, QString::fromLatin1("The catalog's signature is wrong, so it may have been changed on the "
                                          "way. Not using it."));
            return;
        }
        if (m_config->get(QLatin1String(SignatureSeenKey)) != QLatin1String("1"))
            m_config->set(QLatin1String(SignatureSeenKey), QLatin1String("1"));
        signature = QLatin1String("signed");
    } else {
#if STORE_ACCEPT_UNSIGNED_CATALOG
        if (m_config->get(QLatin1String(SignatureSeenKey)) == QLatin1String("1")) {
            fail(job, QString::fromLatin1("The catalog has no signature, but this phone has had signed ones. "
                                          "Not using it."));
            return;
        }
        signature = QLatin1String("unsigned");
#else
        fail(job, QString::fromLatin1("The catalog has no signature (catalog.json.sig is missing). Not using it."));
        return;
#endif
    }
    const int id = job->id;
    const QString text = QString::fromUtf8(job->catalog.constData(), job->catalog.size());
    release(job, false);
    m_catalogSignature = signature;
    emit textDone(id, 200, text);
}

QString Fetcher::describe(Job *job, QNetworkReply *reply) const
{
    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    if (status == 404)
        return QString::fromLatin1("%1 is not on the server (404)").arg(job->file);
    if (status == 403 || status == 429)
        return QString::fromLatin1("The server refused the request (%1). Try again later.").arg(status);
    if (status >= 500)
        return QString::fromLatin1("The server has a problem (%1). Try again later.").arg(status);
    switch (reply->error()) {
    case QNetworkReply::SslHandshakeFailedError:
        if (job->relay)
            return QString::fromLatin1("The relay's certificate is not the one pinned. If you changed it on the "
                                       "server, reset the pin in Settings.");
        return QString::fromLatin1("Secure connection failed. Direct mode needs a firmware with TLS 1.2 and "
                                   "current certificates (Reborn CFW). Use Relay in Settings otherwise.");
    case QNetworkReply::HostNotFoundError:
        return QString::fromLatin1("Cannot find the server. Is the phone online?");
    case QNetworkReply::ConnectionRefusedError:
    case QNetworkReply::TimeoutError:
        return QString::fromLatin1("Cannot reach the server");
    case QNetworkReply::OperationCanceledError:
        return QString::fromLatin1("Cancelled");
    default:
        break;
    }
    if (status != 0 && status != 200)
        return QString::fromLatin1("Unexpected answer from the server (%1)").arg(status);
    return reply->errorString();
}

// ---------------------------------------------------------------- cleanup and TLS

void Fetcher::fail(Job *job, const QString &message)
{
    const int id = job->id;
    const bool download = job->isDownload;
    release(job, true);
    if (download)
        emit downloadDone(id, false, QString(), message);
    else
        emit textDone(id, 0, message);
}

void Fetcher::release(Job *job, bool removePart)
{
    if (job->reply) {
        job->reply->disconnect(this);
        job->reply->abort();
        job->reply->deleteLater();
        job->reply = 0;
    }
    if (job->out) {
        const QString part = job->out->fileName();
        job->out->close();
        delete job->out;
        job->out = 0;
        if (removePart)
            QFile::remove(part);
    }
    m_jobs.remove(job->id);
    delete job;
}

// Relay only: trust on first use. The first certificate seen at host:port is remembered (SHA-256
// of its DER encoding) and from then on only that one is accepted. A different one leaves the error
// in place, so the request fails instead of reaching a stranger. A pin from an early build (SHA-1,
// 40 hex digits) is accepted once more and upgraded to SHA-256 in place.
// Direct mode never lands here with an exception: a certificate error is a failed request.
void Fetcher::onSslErrors(QNetworkReply *reply, const QList<QSslError> &)
{
    Job *job = jobOf(reply);
    if (!job || !job->relay)
        return;
    const QUrl url = reply->url();
    if (url.host().toLower() != relayHost() || url.port(443) != relayPort())
        return;
    const QSslCertificate cert = reply->sslConfiguration().peerCertificate();
    if (cert.isNull())
        return;
    const QByteArray der = cert.toDer();
    Sha256 hash;
    hash.update(der.constData(), size_t(der.size()));
    char hex[65];
    hash.finalHex(hex);
    const QString fingerprint = QString::fromLatin1(hex);
    const QString pinned = m_config->get(pinKey());
    bool accept = false;
    if (pinned.isEmpty()) {
        m_config->set(pinKey(), fingerprint);
        accept = true;
    } else if (pinned == fingerprint) {
        accept = true;
    } else if (pinned.size() == 40
               && pinned == QString::fromLatin1(QCryptographicHash::hash(der, QCryptographicHash::Sha1).toHex())) {  // NOSONAR: legacy SHA-1 pin migration compare only; new pins are SHA-256 (above)
        m_config->set(pinKey(), fingerprint);
        accept = true;
    }
    // The one place a certificate error is waved through: the relay's own certificate, and only when it
    // is the pinned one (or the first one seen, which then becomes the pin). Any other certificate
    // leaves the error in place and the request fails.
    if (accept)
        reply->ignoreSslErrors(); // NOSONAR: trust-on-first-use pin checked above; the relay has no CA-signed certificate
}
