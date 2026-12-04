#include "relaynet.h"

#include <QDir>
#include <QHostAddress>
#include <QMutexLocker>
#include <QNetworkConfigurationManager>
#include <QNetworkDiskCache>
#include <QNetworkRequest>
#include <QNetworkSession>
#include <QRegExp>
#include <QUdpSocket>

static const quint16 kDiscoveryPort = 8800;
static const int kProbeCount = 4;

// --- RelayConfig ----------------------------------------------------------

RelayConfig &RelayConfig::instance()
{
    static RelayConfig config;
    return config;
}

void RelayConfig::set(const QUrl &base, const QByteArray &token)
{
    QMutexLocker locker(&m_lock);
    m_host = base.host();
    m_port = base.port(80);
    m_token = token;
}

bool RelayConfig::matches(const QUrl &url, QByteArray *token) const
{
    QMutexLocker locker(&m_lock);
    if (m_host.isEmpty() || m_token.isEmpty())
        return false;
    if (url.host() != m_host || url.port(80) != m_port)
        return false;
    *token = m_token;
    return true;
}

// --- RelayNam -------------------------------------------------------------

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

void RelayNet::publish()
{
    RelayConfig::instance().set(QUrl(m_base), m_token);
}

QString RelayNet::normalize(const QString &address) const
{
    QString a = address.trimmed();
    if (a.isEmpty())
        return QString();
    if (!a.startsWith(QLatin1String("http://")) && !a.startsWith(QLatin1String("https://")))
        a.prepend(QLatin1String("http://"));
    QUrl url(a);
    if (!url.isValid() || url.host().isEmpty())
        return QString();
    if (url.port() == -1)
        url.setPort(8800);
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
        // two fields out directly.
        QString text = QString::fromUtf8(data);
        QRegExp port(QLatin1String("\"port\"\\s*:\\s*(\\d+)"));
        QRegExp name(QLatin1String("\"name\"\\s*:\\s*\"([^\"]*)\""));
        if (!text.contains(QLatin1String("\"symspot\"")) || port.indexIn(text) < 0)
            continue;
        QString url = QLatin1String("http://") + from.toString() + QLatin1Char(':') + port.cap(1);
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
