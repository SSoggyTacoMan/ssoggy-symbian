#include "relay.h"
#include "version.h"

#include <QAtomicInt>
#include <QCryptographicHash>
#include <QDesktopServices>
#include <QDir>
#include <QMutex>
#include <QMutexLocker>
#include <QNetworkDiskCache>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QSettings>
#include <QSslCertificate>
#include <QSslConfiguration>

namespace {
QMutex g_lock;
QString g_host;
int g_port = -1;
QByteArray g_key;
QString g_pendingHost;
int g_pendingPort = -1;
QByteArray g_pendingKey;
QByteArray g_pin;         // hex SHA-1 of the pinned certificate (DER); Qt 4.7 has no SHA-256
QByteArray g_pendingPin;

QString hint(const QByteArray &pin)
{
    // "AB:CD:EF:01:23:45" - enough to compare by eye with what the server owner sees.
    QString out;
    for (int i = 0; i + 1 < pin.size() && i < 12; i += 2) {
        if (!out.isEmpty())
            out += QLatin1Char(':');
        out += QString::fromLatin1(pin.mid(i, 2)).toUpper();
    }
    return out;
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
    {
        QMutexLocker l(&g_lock);
        g_pin = s.value("relay/pin").toByteArray();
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
    return QString::fromLatin1(QCryptographicHash::hash(seed, QCryptographicHash::Sha1).toHex().left(16));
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
        if (!g_pendingPin.isEmpty() && host == g_pendingHost && port == g_pendingPort)
            g_pin = g_pendingPin;
        else if (relayUrl() != old)
            g_pin.clear();
    }
    QSettings s;
    s.setValue("relay/address", m_address);
    s.setValue("relay/key", m_key);
    s.setValue("relay/pin", g_pin);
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
}

bool Config::keyFor(const QUrl &url, QByteArray *key)
{
    const QString host = url.host().toLower();
    const int port = url.port(url.scheme() == QLatin1String("https") ? 443 : 80);
    QMutexLocker l(&g_lock);
    if (!g_pendingHost.isEmpty() && host == g_pendingHost && port == g_pendingPort) {
        *key = g_pendingKey;
        return !key->isEmpty();
    }
    if (!g_host.isEmpty() && host == g_host && port == g_port) {
        *key = g_key;
        return !key->isEmpty();
    }
    return false;
}

bool Config::acceptCertificate(const QUrl &url, const QByteArray &fingerprint)
{
    if (url.scheme() != QLatin1String("https") || fingerprint.isEmpty())
        return false;
    const QString host = url.host().toLower();
    const int port = url.port(443);
    QMutexLocker l(&g_lock);
    if (!g_pendingHost.isEmpty() && host == g_pendingHost && port == g_pendingPort) {
        if (g_pendingPin.isEmpty())
            g_pendingPin = fingerprint;  // the user is testing this server right now
        return g_pendingPin == fingerprint;
    }
    if (!g_host.isEmpty() && host == g_host && port == g_port) {
        if (g_pin.isEmpty()) {
            g_pin = fingerprint;
            QSettings().setValue("relay/pin", g_pin);
        }
        return g_pin == fingerprint;
    }
    return false;
}

RelayNam::RelayNam(QObject *parent, bool diskCache)
    : QNetworkAccessManager(parent)
{
    connect(this, SIGNAL(sslErrors(QNetworkReply*,QList<QSslError>)),
            this, SLOT(onSslErrors(QNetworkReply*,QList<QSslError>)));
    if (diskCache) {
        QString dir = QDesktopServices::storageLocation(QDesktopServices::CacheLocation);
        if (dir.isEmpty())
            dir = QDesktopServices::storageLocation(QDesktopServices::DataLocation);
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

QNetworkReply *RelayNam::createRequest(Operation op, const QNetworkRequest &req, QIODevice *outgoingData)
{
    QByteArray key;
    if (Config::keyFor(req.url(), &key)) {
        QNetworkRequest r(req);
        r.setRawHeader("X-Api-Key", key);
        return QNetworkAccessManager::createRequest(op, r, outgoingData);
    }
    return QNetworkAccessManager::createRequest(op, req, outgoingData);
}

void RelayNam::onSslErrors(QNetworkReply *reply, const QList<QSslError> &errors)
{
    // Only the relay's own pinned certificate is let through; the request (and the key in it)
    // is sent only after this, so a wrong certificate never sees the key.
    const QSslCertificate cert = reply->sslConfiguration().peerCertificate();
    const QByteArray fp = cert.isNull() ? QByteArray() : cert.digest(QCryptographicHash::Sha1).toHex();
    if (Config::acceptCertificate(reply->url(), fp))
        reply->ignoreSslErrors(errors);
}

QNetworkAccessManager *RelayNamFactory::create(QObject *parent)
{
    return new RelayNam(parent);
}
