#include "relay.h"
#include "sha256.h"
#include "storage.h"
#include "version.h"

#include <QAtomicInt>
#include <QBuffer>
#include <QCryptographicHash>
#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QMutex>
#include <QMutexLocker>
#include <QNetworkDiskCache>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QPointer>
#include <QSettings>
#include <QSslCertificate>
#include <QSslConfiguration>
#include <QSslSocket>

namespace {
QMutex g_lock;
QString g_host;
int g_port = -1;
QByteArray g_key;
QString g_pendingHost;
int g_pendingPort = -1;
QByteArray g_pendingKey;
QByteArray g_pin;         // hex SHA-256 of the pinned certificate (DER), sha256.cpp: Qt 4.7 stops at SHA-1
QByteArray g_oldPin;      // hex SHA-1 pin from before 1.2: matched once, then replaced by the SHA-256 one
QByteArray g_pendingPin;
QByteArray g_seenPin;     // the certificate behind a "new"/"changed" problem
QString g_problem;        // "", "new", "changed"
bool g_sign = false;      // plain http to a relay with signed requests (proto >= 2)
int g_clockOffset = 0;    // relay clock - ours, seconds
QByteArray g_healthNonce; // the nonce of the /health request whose time we wait for
qint64 g_healthNonceAt = 0;
int g_boots = 0;          // app starts on this install: keeps nonces unique across restarts  // when it was made (ms); an answer more than a minute later is not taken
QPointer<Config> g_config;

QByteArray hex(const unsigned char *d, int n)
{
    return QByteArray(reinterpret_cast<const char *>(d), n).toHex();
}

QByteArray sha256hex(const QByteArray &data)
{
    unsigned char out[32];
    belle::sha256(data.constData(), data.size(), out);
    return hex(out, 32);
}

// A nonce nobody without the key can guess: HMAC with the phone's signing secret over inputs that never
// repeat (time, a counter, a per-install boot count, qrand, an address). Time and counter alone would be
// predictable: someone on the Wi-Fi could fetch the relay's answer for a guessed /health nonce ahead of time
// and replay it later. Called with g_lock held or with a key passed in.
QByteArray unguessableNonce(const QByteArray &key, const void *salt)
{
    static QAtomicInt counter;
    const int boots = g_boots;  // set once in Config's constructor, before any request
    unsigned char secret[32];
    const QByteArray seed = QByteArray("symchat-sign\n") + key;
    belle::sha256(seed.constData(), seed.size(), secret);
    const QByteArray input = QByteArray("symchat-nonce\n") + QByteArray::number(QDateTime::currentMSecsSinceEpoch())
                             + '/' + QByteArray::number(counter.fetchAndAddOrdered(1)) + '/' + QByteArray::number(boots)
                             + '/' + QByteArray::number(qrand()) + '/' + QByteArray::number(quintptr(salt));
    unsigned char mac[32];
    belle::hmacSha256(secret, sizeof secret, input.constData(), input.size(), mac);
    return hex(mac, 32).left(32);
}

QString pairs(const QByteArray &pin, int count, int perLine)
{
    // "AB:CD:EF:01:23:45" - the form `openssl x509 -fingerprint -sha256` prints, to compare by eye.
    QString out;
    for (int i = 0, n = 0; i + 1 < pin.size() && n < count; i += 2, ++n) {
        if (n > 0)
            out += (perLine > 0 && n % perLine == 0) ? QLatin1Char('\n') : QLatin1Char(':');
        out += QString::fromLatin1(pin.mid(i, 2)).toUpper();
    }
    return out;
}

QString hint(const QByteArray &pin)
{
    return pairs(pin, 6, 0);
}

// Called with g_lock held, from any thread: tell the GUI thread a certificate needs the user.
void flagCertificate(const QString &problem, const QByteArray &seen)
{
    if (g_problem == problem && g_seenPin == seen)
        return;
    g_problem = problem;
    g_seenPin = seen;
    if (g_config)
        QMetaObject::invokeMethod(g_config, "onCertificateEvent", Qt::QueuedConnection);
}

void split(const QString &url, QString *host, int *port)
{
    QUrl u(url);
    *host = u.host().toLower();
    *port = u.port(u.scheme() == QLatin1String("https") ? 443 : 80);
}
}

Config::Config(QObject *parent)
    : QObject(parent)
{
    QSettings s;
    m_address = s.value("relay/address", QString::fromLatin1(BELLE_DEFAULT_SERVER)).toString();
    m_key = s.value("relay/key").toString();
    m_notifications = s.value("ui/notifications", true).toBool();
    m_vibrate = s.value("ui/vibrate", true).toBool();
    m_tone = s.value("ui/tone", true).toBool();
    m_proto = s.value("relay/proto", 1).toInt();
    g_boots = s.value("relay/boots", 0).toInt() + 1;
    s.setValue("relay/boots", g_boots);
    {
        QMutexLocker l(&g_lock);
        g_pin = s.value("relay/pin256").toByteArray();
        g_oldPin = g_pin.isEmpty() ? s.value("relay/pin").toByteArray() : QByteArray();
        g_config = this;
    }
    // The built-in server got a new name: same server, key and certificate. main.qml moves what
    // it keeps per address (movedFromUrl). The old name stays saved until it says it is done, so a
    // move cut short is finished on the next start.
    if (normalize(m_address) == normalize(QString::fromLatin1(BELLE_OLD_SERVER))) {
        if (!m_key.isEmpty()) {  // without a key nothing is kept yet
            s.setValue("relay/movedFromUrl", relayUrl());
            s.setValue("relay/movedFromTag", accountTag());
        }
        m_address = QString::fromLatin1(BELLE_DEFAULT_SERVER);
        s.setValue("relay/address", m_address);
    }
    m_movedFromUrl = s.value("relay/movedFromUrl").toString();
    m_movedFromTag = s.value("relay/movedFromTag").toString();
    publish();
}

QString Config::normalize(const QString &address) const
{
    QString a = address.trimmed();
    if (a.isEmpty())
        return QString();
    while (a.endsWith(QLatin1Char('/')))
        a.chop(1);
    if (!a.startsWith(QLatin1String("http://")) && !a.startsWith(QLatin1String("https://"))) {
        // No scheme: pick it from the port. None given means the internet relay behind TLS;
        // a LAN relay is typed with its port (192.168.1.10:8080) and speaks plain http.
        const QUrl probe(QLatin1String("http://") + a);
        const int port = probe.port(-1);
        if (port == -1 && !probe.host().isEmpty())
            a = QLatin1String("https://") + a + QLatin1Char(':') + QString::number(BELLE_TLS_PORT);
        else if (port == 443 || port == BELLE_TLS_PORT)
            a.prepend(QLatin1String("https://"));
        else
            a.prepend(QLatin1String("http://"));
    }
    QUrl u(a);
    if (!u.isValid() || u.host().isEmpty())
        return QString();
    return a;
}

QString Config::relayUrl() const { return normalize(m_address); }
QString Config::address() const { return m_address; }
bool Config::configured() const { return !relayUrl().isEmpty() && !m_key.isEmpty(); }
QString Config::keyHint() const { return m_key.isEmpty() ? QString() : QString::fromLatin1("...") + m_key.right(4); }
// Names the account (relay and personal key) without revealing the key: the phone keys
// per-account state such as "linked here before" on it.
QString Config::accountTag() const
{
    if (m_key.isEmpty())
        return QString();
    QByteArray seed = relayUrl().toUtf8() + '\n' + m_key.toUtf8();
    return QString::fromLatin1(QCryptographicHash::hash(seed, QCryptographicHash::Sha1).toHex().left(16));  // NOSONAR: local per-account storage namespace only (never sent); changing the digest would orphan queued outbox state
}
bool Config::notifications() const { return m_notifications; }
bool Config::vibrate() const { return m_vibrate; }
bool Config::tone() const { return m_tone; }
QString Config::version() const { return QString::fromLatin1(BELLE_VERSION); }
QString Config::defaultServer() const { return QString::fromLatin1(BELLE_DEFAULT_SERVER); }
QString Config::movedFromUrl() const { return m_movedFromUrl; }
QString Config::movedFromTag() const { return m_movedFromTag; }

void Config::moveDone()
{
    m_movedFromUrl.clear();
    m_movedFromTag.clear();
    QSettings s;
    s.remove("relay/movedFromUrl");
    s.remove("relay/movedFromTag");
}

QString Config::certHint() const
{
    QMutexLocker l(&g_lock);
    return hint(g_pin);
}

QString Config::pendingCertHint() const
{
    QMutexLocker l(&g_lock);
    return hint(g_pendingPin);
}

bool Config::sslSupported() const { return QSslSocket::supportsSsl(); }

QString Config::certProblem() const
{
    QMutexLocker l(&g_lock);
    return g_problem;
}

QString Config::seenCertText() const
{
    QMutexLocker l(&g_lock);
    return pairs(g_seenPin, 32, 8);
}

void Config::trustSeen()
{
    {
        QMutexLocker l(&g_lock);
        if (g_seenPin.isEmpty() || g_problem != QLatin1String("new"))
            return;  // a changed certificate is only replaced after Forget, never with one tap
        g_pin = g_seenPin;
        g_oldPin.clear();
        g_problem.clear();
        g_seenPin.clear();
        QSettings s;
        s.setValue("relay/pin256", g_pin);
        s.remove("relay/pin");
    }
    emit certificateEvent();
    emit changed();
}

void Config::forgetCertificate()
{
    {
        QMutexLocker l(&g_lock);
        g_pin.clear();
        g_oldPin.clear();
        g_problem.clear();
        g_seenPin.clear();
        QSettings s;
        s.remove("relay/pin256");
        s.remove("relay/pin");
    }
    emit certificateEvent();
    emit changed();
}

void Config::onCertificateEvent()
{
    emit certificateEvent();
}

int Config::relayProto() const { return m_proto; }

void Config::setRelayProto(int proto)
{
    // Only ever up for the same relay: on plain http anyone on the path can answer /health, and a
    // forged "proto 1" must not talk the phone back into sending its key. save() resets it to 1 when
    // the address changes, the one way down.
    if (proto <= m_proto)
        return;
    m_proto = proto;
    QSettings().setValue("relay/proto", proto);
    publish();
    emit changed();
}

bool Config::signsRequests() const
{
    QMutexLocker l(&g_lock);
    return g_sign;
}

QString Config::healthNonce()
{
    QMutexLocker l(&g_lock);
    g_healthNonce = unguessableNonce(g_key, &g_healthNonce);
    g_healthNonceAt = QDateTime::currentMSecsSinceEpoch();
    return QString::fromLatin1(g_healthNonce);
}

bool Config::acceptRelayTime(double relayTime, const QString &timeSig)
{
    const qint64 t = qint64(relayTime);
    QMutexLocker l(&g_lock);
    if (!g_sign) {
        // https or an old relay: requests carry the key, not a time; nothing depends on the offset.
        g_clockOffset = int(t - qint64(QDateTime::currentDateTime().toTime_t()));
        return true;
    }
    if (g_healthNonce.isEmpty() || timeSig.size() != 64
            || QDateTime::currentMSecsSinceEpoch() - g_healthNonceAt > 60000)
        return false;  // unproven or stale: keep the offset we had
    const QByteArray want = timeProof(g_key, t, g_healthNonce);
    const QByteArray got = timeSig.toLatin1().toLower();
    unsigned char diff = 0;  // constant time, like hmac.compare_digest
    for (int i = 0; i < 64; ++i)
        diff |= static_cast<unsigned char>(want.at(i) ^ got.at(i));
    if (diff != 0)
        return false;
    g_healthNonce.clear();  // one answer per nonce: a replayed /health reply is not taken twice
    g_clockOffset = int(t - qint64(QDateTime::currentDateTime().toTime_t()));
    return true;
}

QByteArray Config::timeProof(const QByteArray &key, qint64 relayTime, const QByteArray &nonce)
{
    unsigned char secret[32];
    const QByteArray signSeed = QByteArray("symchat-sign\n") + key;
    belle::sha256(signSeed.constData(), signSeed.size(), secret);
    const QByteArray message = QByteArray("symchat-time\n") + QByteArray::number(relayTime) + '\n' + nonce;
    unsigned char mac[32];
    belle::hmacSha256(secret, sizeof secret, message.constData(), message.size(), mac);
    return hex(mac, 32);
}

void Config::setNotifications(bool on)
{
    if (on == m_notifications)
        return;
    m_notifications = on;
    QSettings().setValue("ui/notifications", on);
    emit changed();
}

void Config::setVibrate(bool on)
{
    if (on == m_vibrate)
        return;
    m_vibrate = on;
    QSettings().setValue("ui/vibrate", on);
    emit changed();
}

void Config::setTone(bool on)
{
    if (on == m_tone)
        return;
    m_tone = on;
    QSettings().setValue("ui/tone", on);
    emit changed();
}

void Config::save(const QString &address, const QString &key)
{
    const QString old = relayUrl();
    m_address = address.trimmed();
    if (!key.trimmed().isEmpty())
        m_key = key.trimmed();
    {
        // The certificate accepted while testing this address becomes the pinned one. Another
        // address without a test starts over (trusted on first use).
        QMutexLocker l(&g_lock);
        QString host;
        int port;
        split(relayUrl(), &host, &port);
        if (!g_pendingPin.isEmpty() && host == g_pendingHost && port == g_pendingPort) {
            g_pin = g_pendingPin;
            g_oldPin.clear();
        } else if (relayUrl() != old) {
            g_pin.clear();
            g_oldPin.clear();
        }
        g_problem.clear();
        g_seenPin.clear();
    }
    QSettings s;
    s.setValue("relay/address", m_address);
    s.setValue("relay/key", m_key);
    s.setValue("relay/pin256", g_pin);
    s.remove("relay/pin");
    if (relayUrl() != old) {
        m_proto = 1;  // a new relay says its level again on /health
        s.setValue("relay/proto", 1);
    }
    s.sync();
    clearPending();
    publish();
    emit changed();
}

void Config::setPending(const QString &address, const QString &key)
{
    QMutexLocker l(&g_lock);
    split(normalize(address), &g_pendingHost, &g_pendingPort);
    g_pendingPin.clear();
    g_pendingKey = key.trimmed().isEmpty() ? m_key.toUtf8() : key.trimmed().toUtf8();
}

void Config::clearPending()
{
    QMutexLocker l(&g_lock);
    g_pendingHost.clear();
    g_pendingPort = -1;
    g_pendingKey.clear();
    g_pendingPin.clear();
}

void Config::publish()
{
    QMutexLocker l(&g_lock);
    split(relayUrl(), &g_host, &g_port);
    g_key = m_key.toUtf8();
    g_sign = m_proto >= 2 && relayUrl().startsWith(QLatin1String("http://"));   // NOSONAR: finds plain http, to sign it
}

bool Config::keyFor(const QUrl &url, QByteArray *key, bool *sign)
{
    const QString host = url.host().toLower();
    const int port = url.port(url.scheme() == QLatin1String("https") ? 443 : 80);
    if (sign)
        *sign = false;
    QMutexLocker l(&g_lock);
    if (!g_pendingHost.isEmpty() && host == g_pendingHost && port == g_pendingPort) {
        // Testing a new address: its level is not known yet, so the key goes as a header.
        *key = g_pendingKey;
        return !key->isEmpty();
    }
    if (!g_host.isEmpty() && host == g_host && port == g_port) {
        *key = g_key;
        if (sign)
            *sign = g_sign && url.scheme() == QLatin1String("http");
        return !key->isEmpty();
    }
    return false;
}

bool Config::acceptCertificate(const QUrl &url, const QByteArray &sha256, const QByteArray &sha1)
{
    if (url.scheme() != QLatin1String("https") || sha256.isEmpty())
        return false;
    const QString host = url.host().toLower();
    const int port = url.port(443);
    QMutexLocker l(&g_lock);
    if (!g_pendingHost.isEmpty() && host == g_pendingHost && port == g_pendingPort) {
        if (g_pendingPin.isEmpty())
            g_pendingPin = sha256;  // the user is testing this server right now and sees its hint
        return g_pendingPin == sha256;
    }
    if (g_host.isEmpty() || host != g_host || port != g_port)
        return false;
    if (!g_pin.isEmpty()) {
        if (g_pin == sha256)
            return true;
        flagCertificate(QLatin1String("changed"), sha256);
        return false;
    }
    if (!g_oldPin.isEmpty()) {
        if (g_oldPin == sha1) {
            // Pinned by an older version: same certificate, now remembered by its SHA-256.
            g_pin = sha256;
            g_oldPin.clear();
            QSettings s;
            s.setValue("relay/pin256", g_pin);
            s.remove("relay/pin");
            return true;
        }
        flagCertificate(QLatin1String("changed"), sha256);
        return false;
    }
    // Nothing pinned (first use, or after Forget): the user decides in the trust dialog.
    flagCertificate(QLatin1String("new"), sha256);
    return false;
}

void Config::signRequest(QNetworkRequest *req, const QByteArray &method, const QByteArray &key, const QByteArray &body)
{
    // signing.py on the relay: HMAC-SHA256 over method, target, time, nonce and the body's SHA-256,
    // keyed with sha256("symchat-sign\n" + key). The key itself never leaves the phone.
    unsigned char secret[32];
    const QByteArray signSeed = QByteArray("symchat-sign\n") + key;
    belle::sha256(signSeed.constData(), signSeed.size(), secret);
    const QByteArray id = sha256hex(QByteArray("symchat-id\n") + key).left(32);

    int offset;
    {
        QMutexLocker l(&g_lock);
        offset = g_clockOffset;
    }
    const QByteArray ts = QByteArray::number(qint64(QDateTime::currentDateTime().toTime_t()) + offset);
    const QByteArray nonce = unguessableNonce(key, req);
    QByteArray target = req->url().toEncoded(QUrl::RemoveScheme | QUrl::RemoveAuthority | QUrl::RemoveFragment);
    if (target.isEmpty())
        target = "/";
    const QByteArray message = method.toUpper() + '\n' + target + '\n' + ts + '\n' + nonce + '\n' + sha256hex(body);
    unsigned char sig[32];
    belle::hmacSha256(secret, sizeof secret, message.constData(), message.size(), sig);
    req->setRawHeader("X-Belle-Id", id);
    req->setRawHeader("X-Belle-Time", ts);
    req->setRawHeader("X-Belle-Nonce", nonce);
    req->setRawHeader("X-Belle-Sig", hex(sig, 32));
}

RelayNam::RelayNam(QObject *parent, bool diskCache)
    : QNetworkAccessManager(parent)
{
    connect(this, SIGNAL(sslErrors(QNetworkReply*,QList<QSslError>)),
            this, SLOT(onSslErrors(QNetworkReply*,QList<QSslError>)));
    if (diskCache) {
        const QString dir = Storage::cacheRoot();
        if (!dir.isEmpty()) {
            QNetworkDiskCache *cache = new QNetworkDiskCache(this);
            // QML makes one NAM per thread; each gets its own folder so caches never share files.
            static QAtomicInt counter;
            cache->setCacheDirectory(dir + QLatin1String("/http") + QString::number(counter.fetchAndAddOrdered(1)));
            cache->setMaximumCacheSize(12 * 1024 * 1024);
            setCache(cache);
        }
    }
}

namespace {
QByteArray verb(QNetworkAccessManager::Operation op, const QNetworkRequest &req)
{
    switch (op) {
    case QNetworkAccessManager::HeadOperation: return "HEAD";
    case QNetworkAccessManager::GetOperation: return "GET";
    case QNetworkAccessManager::PutOperation: return "PUT";
    case QNetworkAccessManager::PostOperation: return "POST";
    case QNetworkAccessManager::DeleteOperation: return "DELETE";
    default: return req.attribute(QNetworkRequest::CustomVerbAttribute).toByteArray();
    }
}
}

QNetworkReply *RelayNam::createRequest(Operation op, const QNetworkRequest &req, QIODevice *outgoingData)
{
    QByteArray key;
    bool sign = false;
    if (!Config::keyFor(req.url(), &key, &sign))
        return QNetworkAccessManager::createRequest(op, req, outgoingData);
    QNetworkRequest r(req);
    if (!sign) {
        r.setRawHeader("X-Api-Key", key);
        return QNetworkAccessManager::createRequest(op, r, outgoingData);
    }
    // Plain http: sign. The body is read here to hash it and handed on in a buffer the reply owns.
    QByteArray body;
    QBuffer *copy = 0;
    if (outgoingData) {
        body = outgoingData->readAll();
        copy = new QBuffer;
        copy->setData(body);
        copy->open(QIODevice::ReadOnly);
    }
    Config::signRequest(&r, verb(op, req), key, body);
    QNetworkReply *reply = QNetworkAccessManager::createRequest(op, r, copy);
    if (copy)
        copy->setParent(reply);
    return reply;
}

void RelayNam::onSslErrors(QNetworkReply *reply, const QList<QSslError> &errors)
{
    // Only the relay's own pinned certificate is let through; the request (and the key in it)
    // is sent only after this, so a wrong certificate never sees the key.
    const QSslCertificate cert = reply->sslConfiguration().peerCertificate();
    if (cert.isNull())
        return;
    const QByteArray fp256 = sha256hex(cert.toDer());
    const QByteArray fp1 = cert.digest(QCryptographicHash::Sha1).toHex();  // NOSONAR: legacy SHA-1 pin migration compare; new pins are SHA-256 (fp256 above)
    if (Config::acceptCertificate(reply->url(), fp256, fp1))
        reply->ignoreSslErrors(errors);
}

QNetworkAccessManager *RelayNamFactory::create(QObject *parent)
{
    return new RelayNam(parent);
}
