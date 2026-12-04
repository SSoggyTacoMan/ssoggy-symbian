#include "relay.h"
#include "version.h"

#include <QAtomicInt>
#include <QDesktopServices>
#include <QDir>
#include <QMutex>
#include <QMutexLocker>
#include <QNetworkDiskCache>
#include <QNetworkRequest>
#include <QSettings>

namespace {
QMutex g_lock;
QString g_host;
int g_port = -1;
QByteArray g_key;
QString g_pendingHost;
int g_pendingPort = -1;
QByteArray g_pendingKey;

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
    m_address = s.value("relay/address").toString();
    m_key = s.value("relay/key").toString();
    m_notifications = s.value("ui/notifications", true).toBool();
    m_vibrate = s.value("ui/vibrate", true).toBool();
    publish();
}

QString Config::normalize(const QString &address) const
{
    QString a = address.trimmed();
    if (a.isEmpty())
        return QString();
    if (!a.startsWith(QLatin1String("http://")) && !a.startsWith(QLatin1String("https://")))
        a.prepend(QLatin1String("http://"));
    while (a.endsWith(QLatin1Char('/')))
        a.chop(1);
    QUrl u(a);
    if (!u.isValid() || u.host().isEmpty())
        return QString();
    return a;
}

QString Config::relayUrl() const { return normalize(m_address); }
QString Config::address() const { return m_address; }
bool Config::configured() const { return !relayUrl().isEmpty() && !m_key.isEmpty(); }
QString Config::keyHint() const { return m_key.isEmpty() ? QString() : QString::fromLatin1("...") + m_key.right(4); }
bool Config::notifications() const { return m_notifications; }
bool Config::vibrate() const { return m_vibrate; }
QString Config::version() const { return QString::fromLatin1(BELLE_VERSION); }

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

void Config::save(const QString &address, const QString &key)
{
    m_address = address.trimmed();
    if (!key.trimmed().isEmpty())
        m_key = key.trimmed();
    QSettings s;
    s.setValue("relay/address", m_address);
    s.setValue("relay/key", m_key);
    s.sync();
    clearPending();
    publish();
    emit changed();
}

void Config::setPending(const QString &address, const QString &key)
{
    QMutexLocker l(&g_lock);
    split(normalize(address), &g_pendingHost, &g_pendingPort);
    g_pendingKey = key.trimmed().isEmpty() ? m_key.toUtf8() : key.trimmed().toUtf8();
}

void Config::clearPending()
{
    QMutexLocker l(&g_lock);
    g_pendingHost.clear();
    g_pendingPort = -1;
    g_pendingKey.clear();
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

RelayNam::RelayNam(QObject *parent, bool diskCache)
    : QNetworkAccessManager(parent)
{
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

QNetworkAccessManager *RelayNamFactory::create(QObject *parent)
{
    return new RelayNam(parent);
}
