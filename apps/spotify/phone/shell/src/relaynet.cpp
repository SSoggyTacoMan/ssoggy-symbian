#include "relaynet.h"
#include "sha256.h"

#include <QDir>
#include <QHostAddress>
#include <QMutexLocker>
#include <QNetworkConfigurationManager>
#include <QNetworkDiskCache>
#include <QNetworkRequest>
#include <QNetworkSession>
#include <QRegExp>
#include <QUdpSocket>
#ifndef QT_NO_OPENSSL
#include <QCryptographicHash>
#include <QNetworkReply>
#include <QSslCertificate>
#include <QSslConfiguration>
#include <QSslError>
#include <QSslSocket>
#endif

static const quint16 kDiscoveryPort = 8800;
static const int kHttpPort = 8800;
static const int kHttpsPort = 8801;
static const int kProbeCount = 4;

// --- RelayConfig ----------------------------------------------------------

RelayConfig &RelayConfig::instance()
{
    static RelayConfig config;
    return config;
}

QString RelayConfig::key(const QUrl &url)
{
    int fallback = url.scheme() == QLatin1String("https") ? 443 : 80;
    return url.host() + QLatin1Char(':') + QString::number(url.port(fallback));
}

void RelayConfig::set(const QUrl &base, const QByteArray &token, const QByteArray &pin)
{
    QMutexLocker locker(&m_lock);
    m_host = base.host();
    m_port = base.port(base.scheme() == QLatin1String("https") ? 443 : 80);
    m_token = token;
    if (pin != m_pin) {
        m_mismatch = false;
        m_upgrade.clear();
    }
    m_pin = pin;
}

bool RelayConfig::acceptCertificate(const QUrl &url, const QByteArray &sha1, const QByteArray &sha256)
{
    QMutexLocker locker(&m_lock);
    QString k = key(url);
    if (!m_pairing.isEmpty() && k == m_pairing) {
        // Pairing: the phone shows this fingerprint for you to compare, and
        // pins it once you approve.
        m_seen.insert(k, sha256);
        return true;
    }
    bool pairedRelay = url.scheme() == QLatin1String("https")
                       && url.host() == m_host && url.port(443) == m_port;
    if (!pairedRelay || m_pin.isEmpty())
        return false;
    if (m_pin.size() == 64 ? m_pin == sha256 : (m_pin.size() == 40 && m_pin == sha1)) {
        if (m_pin.size() == 40)
            m_upgrade = sha256;
        return true;
    }
    m_mismatch = true;
    return false;
}

QByteArray RelayConfig::upgradedPin() const
{
    QMutexLocker locker(&m_lock);
    return m_pin.size() == 40 ? m_upgrade : QByteArray();
}

void RelayConfig::setPairingTarget(const QUrl &url)
{
    QMutexLocker locker(&m_lock);
    m_pairing = url.isEmpty() ? QString() : key(url);
}

QByteArray RelayConfig::seenFingerprint(const QUrl &url) const
{
    QMutexLocker locker(&m_lock);
    return m_seen.value(key(url));
}

bool RelayConfig::pinMismatch() const
{
    QMutexLocker locker(&m_lock);
    return m_mismatch;
}

bool RelayConfig::matches(const QUrl &url, QByteArray *token) const
{
    QMutexLocker locker(&m_lock);
    if (m_host.isEmpty() || m_token.isEmpty())
        return false;
    bool https = url.scheme() == QLatin1String("https");
    if (url.host() != m_host || url.port(https ? 443 : 80) != m_port)
        return false;
    if (https && m_pin.isEmpty())
        return false;  // never send the token to an unpinned certificate
    *token = m_token;
    return true;
}

// --- RelayNam -------------------------------------------------------------

RelayNam::RelayNam(QObject *parent)
    : QNetworkAccessManager(parent)
{
#ifndef QT_NO_OPENSSL
    connect(this, SIGNAL(sslErrors(QNetworkReply*,QList<QSslError>)),
            this, SLOT(onSslErrors(QNetworkReply*,QList<QSslError>)));
#endif
}

void RelayNam::onSslErrors(QNetworkReply *reply, const QList<QSslError> &errors)
{
#ifndef QT_NO_OPENSSL
    QSslCertificate cert = reply->sslConfiguration().peerCertificate();
    for (int i = 0; cert.isNull() && i < errors.size(); ++i)
        cert = errors.at(i).certificate();
    if (cert.isNull())
        return;
    QByteArray sha1 = cert.digest(QCryptographicHash::Sha1).toHex().toUpper();
    QByteArray sha256 = sha256Hex(cert.toDer());
    if (RelayConfig::instance().acceptCertificate(reply->url(), sha1, sha256))
        reply->ignoreSslErrors();
#else
    Q_UNUSED(reply);
    Q_UNUSED(errors);
#endif
}

QNetworkReply *RelayNam::createRequest(Operation op, const QNetworkRequest &request,
                                       QIODevice *outgoingData)
{
    QByteArray token;
    if (RelayConfig::instance().matches(request.url(), &token)) {
        QNetworkRequest withToken(request);
        withToken.setRawHeader("X-Symspot-Token", token);
        return QNetworkAccessManager::createRequest(op, withToken, outgoingData);
    }
    return QNetworkAccessManager::createRequest(op, request, outgoingData);
}

QNetworkAccessManager *RelayNamFactory::create(QObject *parent)
{
    RelayNam *nam = new RelayNam(parent);
    int index;
    {
        QMutexLocker locker(&m_lock);
        index = m_count++;
    }
    // One folder per manager: QNetworkDiskCache isn't safe to share between
    // threads, and QML loads images in a thread of its own.
    QString dir = m_cacheDir + QLatin1String("/net") + QString::number(index);
    if (QDir().mkpath(dir)) {
        QNetworkDiskCache *cache = new QNetworkDiskCache(nam);
        cache->setCacheDirectory(dir);
        cache->setMaximumCacheSize(index == 0 ? 4 * 1024 * 1024 : 24 * 1024 * 1024);
        nam->setCache(cache);
    }
    return nam;
}

// --- RelayNet -------------------------------------------------------------

RelayNet::RelayNet(QObject *parent)
    : QObject(parent), m_online(false), m_discovering(false), m_probes(0),
      m_session(0), m_udp(0)
{
    m_probeTimer.setInterval(600);
    connect(&m_probeTimer, SIGNAL(timeout()), this, SLOT(sendProbe()));
}

void RelayNet::setBase(const QString &base)
{
    if (base == m_base)
        return;
    m_base = base;
    publish();
    emit baseChanged();
}

void RelayNet::setToken(const QString &token)
{
    QByteArray bytes = token.toLatin1();
    if (bytes == m_token)
        return;
    m_token = bytes;
    publish();
    emit tokenChanged();
}

void RelayNet::setPin(const QString &pin)
{
    QByteArray bytes = pin.toLatin1().toUpper();
    if (bytes == m_pin)
        return;
    m_pin = bytes;
    publish();
    emit pinChanged();
}

void RelayNet::publish()
{
    RelayConfig::instance().set(QUrl(m_base), m_token, m_pin);
}

QString RelayNet::fingerprintFor(const QString &base) const
{
    return QString::fromLatin1(RelayConfig::instance().seenFingerprint(QUrl(base)));
}

bool RelayNet::pinMismatch() const
{
    return RelayConfig::instance().pinMismatch();
}

QString RelayNet::upgradedPin() const
{
    return QString::fromLatin1(RelayConfig::instance().upgradedPin());
}

void RelayNet::setPairingTarget(const QString &base)
{
    RelayConfig::instance().setPairingTarget(base.isEmpty() ? QUrl() : QUrl(base));
}

QString RelayNet::normalize(const QString &address) const
{
    QString a = address.trimmed();
    if (a.isEmpty())
        return QString();
    if (!a.startsWith(QLatin1String("http://")) && !a.startsWith(QLatin1String("https://"))) {
        // No scheme: HTTPS, unless the plain-HTTP port is given.
        QRegExp port(QLatin1String(":(\\d+)/?$"));
        bool plain = port.indexIn(a) >= 0 && port.cap(1).toInt() == kHttpPort;
        a.prepend(plain ? QLatin1String("http://") : QLatin1String("https://"));
    }
    QUrl url(a);
    if (!url.isValid() || url.host().isEmpty())
        return QString();
    if (url.port() == -1)
        url.setPort(url.scheme() == QLatin1String("https") ? kHttpsPort : kHttpPort);
    return url.scheme() + QLatin1String("://") + url.host() + QLatin1Char(':')
           + QString::number(url.port());
}

void RelayNet::connectNetwork()
{
    if (!m_session) {
        QNetworkConfigurationManager manager;
        QNetworkConfiguration config = manager.defaultConfiguration();
        m_session = new QNetworkSession(config, this);
        connect(m_session, SIGNAL(stateChanged(QNetworkSession::State)), this, SLOT(onSessionState()));
        connect(m_session, SIGNAL(opened()), this, SLOT(onSessionState()));
    }
    if (!m_session->isOpen())
        m_session->open();
    onSessionState();
}

void RelayNet::onSessionState()
{
    bool online = m_session && m_session->isOpen();
    if (online != m_online) {
        m_online = online;
        emit onlineChanged();
    }
}

void RelayNet::discover()
{
    if (m_discovering)
        return;
    connectNetwork();
    if (!m_udp) {
        m_udp = new QUdpSocket(this);
        connect(m_udp, SIGNAL(readyRead()), this, SLOT(readReplies()));
    }
    if (m_udp->state() != QAbstractSocket::BoundState && !m_udp->bind(QHostAddress(QHostAddress::Any), quint16(0))) {
        return;
    }
    m_seen.clear();
    m_probes = 0;
    m_discovering = true;
    emit discoveringChanged();
    sendProbe();
    m_probeTimer.start();
}

void RelayNet::sendProbe()
{
    if (m_probes >= kProbeCount) {
        stopDiscovery();
        return;
    }
    ++m_probes;
    const QByteArray probe("SYMSPOT?");
    m_udp->writeDatagram(probe, QHostAddress::Broadcast, kDiscoveryPort);
    // Some access points drop broadcasts; also ask the last known relay directly.
    QUrl last(m_base);
    if (!last.host().isEmpty())
        m_udp->writeDatagram(probe, QHostAddress(last.host()), kDiscoveryPort);
}

void RelayNet::readReplies()
{
    while (m_udp && m_udp->hasPendingDatagrams()) {
        QByteArray data;
        data.resize(int(m_udp->pendingDatagramSize()));
        QHostAddress from;
        if (m_udp->readDatagram(data.data(), data.size(), &from) < 0)
            continue;
        // The reply is tiny JSON; Qt 4.7 has no C++ JSON parser, so pick the
        // fields out directly.
        QString text = QString::fromUtf8(data);
        QRegExp port(QLatin1String("\"port\"\\s*:\\s*(\\d+)"));
        QRegExp name(QLatin1String("\"name\"\\s*:\\s*\"([^\"]*)\""));
        QRegExp tlsPort(QLatin1String("\"tls_port\"\\s*:\\s*(\\d+)"));
        if (!text.contains(QLatin1String("\"symspot\"")) || port.indexIn(text) < 0)
            continue;
        // Prefer the relay's HTTPS port when it has one.
        bool https = tlsPort.indexIn(text) >= 0;
#ifndef QT_NO_OPENSSL
        https = https && QSslSocket::supportsSsl();
#else
        https = false;
#endif
        QString url = https
            ? QLatin1String("https://") + from.toString() + QLatin1Char(':') + tlsPort.cap(1)
            : QLatin1String("http://") + from.toString() + QLatin1Char(':') + port.cap(1);
        if (m_seen.contains(url))
            continue;
        m_seen.append(url);
        emit relayFound(url, name.indexIn(text) >= 0 ? name.cap(1) : from.toString());
    }
}

void RelayNet::stopDiscovery()
{
    m_probeTimer.stop();
    if (m_discovering) {
        m_discovering = false;
        emit discoveringChanged();
    }
}
