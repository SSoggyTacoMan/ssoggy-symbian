#include "streamproxy.h"

#include "relaynet.h"

#include <QHostAddress>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QTcpServer>
#include <QTcpSocket>
#include <QUrl>
#include <QUuid>

namespace {
const int kMaxRequestBytes = 8 * 1024;
const int kChunk = 16 * 1024;
// Copy to the player only while it has less than this waiting; the rest
// stays in the relay connection, so a stalled player slows the relay down
// instead of filling the phone's memory.
const qint64 kMaxQueued = 128 * 1024;
const qint64 kReadBuffer = 256 * 1024;
const char kStreamPath[] = "/v1/stream";
}

// --- StreamProxy ------------------------------------------------------------

StreamProxy::StreamProxy(QNetworkAccessManager *nam, QObject *parent)
    : QObject(parent), m_nam(nam), m_server(new QTcpServer(this))
{
    // 32 hex digits, from the UUID without its braces and dashes.
    QByteArray uuid = QUuid::createUuid().toString().toLatin1();
    for (int i = 0; i < uuid.size(); ++i) {
        char c = uuid.at(i);
        if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F'))
            m_secret += c;
    }
    connect(m_server, SIGNAL(newConnection()), this, SLOT(onConnection()));
    m_server->listen(QHostAddress::LocalHost, 0);
}

QString StreamProxy::local(const QString &relayUrl) const
{
    if (!m_server->isListening())
        return QString();
    QUrl url(relayUrl);
    if (url.path() != QLatin1String(kStreamPath))
        return QString();
    return QLatin1String("http://127.0.0.1:") + QString::number(m_server->serverPort())
           + QLatin1Char('/') + QString::fromLatin1(m_secret)
           + QLatin1Char('/') + QString::fromLatin1(relayUrl.toUtf8().toHex());
}

void StreamProxy::onConnection()
{
    while (m_server->hasPendingConnections()) {
        QTcpSocket *socket = m_server->nextPendingConnection();
        new ProxyConnection(socket, m_nam, m_secret, this);
    }
}

// --- ProxyConnection --------------------------------------------------------

ProxyConnection::ProxyConnection(QTcpSocket *socket, QNetworkAccessManager *nam,
                                 const QByteArray &secret, QObject *parent)
    : QObject(parent), m_socket(socket), m_nam(nam), m_secret(secret),
      m_headersSent(false), m_upstreamDone(false)
{
    socket->setParent(this);
    connect(socket, SIGNAL(readyRead()), this, SLOT(onRequestData()));
    connect(socket, SIGNAL(bytesWritten(qint64)), this, SLOT(pump()));
    connect(socket, SIGNAL(disconnected()), this, SLOT(close()));
    connect(socket, SIGNAL(error(QAbstractSocket::SocketError)), this, SLOT(close()));
}

void ProxyConnection::onRequestData()
{
    if (m_reply || m_headersSent)
        return;  // one request per connection; ignore anything after it
    m_request += m_socket->readAll();
    int end = m_request.indexOf("\r\n\r\n");
    if (end < 0) {
        if (m_request.size() > kMaxRequestBytes)
            fail(431, "Request Header Fields Too Large");
        return;
    }
    // "GET /<secret>/<hex relay URL> HTTP/1.1"
    QList<QByteArray> line = m_request.left(m_request.indexOf("\r\n")).split(' ');
    if (line.size() < 2) {
        fail(400, "Bad Request");
        return;
    }
    QByteArray method = line.at(0);
    QList<QByteArray> parts = line.at(1).split('/');
    if (parts.size() != 3 || !parts.at(0).isEmpty() || parts.at(1) != m_secret) {
        fail(404, "Not Found");
        return;
    }
    QUrl target(QString::fromUtf8(QByteArray::fromHex(parts.at(2))));
    QByteArray token;
    // Only the paired relay's stream: never an open proxy.
    if (target.path() != QLatin1String(kStreamPath)
            || !RelayConfig::instance().matches(target, &token)) {
        fail(403, "Forbidden");
        return;
    }
    if (method == "HEAD") {
        m_socket->write("HTTP/1.0 200 OK\r\nContent-Type: audio/mpeg\r\nConnection: close\r\n\r\n");
        m_socket->disconnectFromHost();
        return;
    }
    if (method != "GET") {
        fail(405, "Method Not Allowed");
        return;
    }
    QNetworkRequest request(target);
    request.setAttribute(QNetworkRequest::CacheLoadControlAttribute, QNetworkRequest::AlwaysNetwork);
    request.setAttribute(QNetworkRequest::CacheSaveControlAttribute, false);
    m_reply = m_nam->get(request);  // RelayNam adds the token and checks the pin
    m_reply->setReadBufferSize(kReadBuffer);
    connect(m_reply, SIGNAL(metaDataChanged()), this, SLOT(onMetaData()));
    connect(m_reply, SIGNAL(readyRead()), this, SLOT(pump()));
    connect(m_reply, SIGNAL(finished()), this, SLOT(onFinished()));
}

void ProxyConnection::onMetaData()
{
    if (!m_reply || m_headersSent)
        return;
    int status = m_reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    if (status == 0)
        return;  // not the response headers yet
    if (status != 200) {
        fail(502, "Bad Gateway");
        return;
    }
    QByteArray type = m_reply->rawHeader("Content-Type");
    if (type.isEmpty())
        type = "audio/mpeg";
    m_socket->write("HTTP/1.0 200 OK\r\nContent-Type: " + type
                    + "\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n");
    m_headersSent = true;
    pump();
}

void ProxyConnection::pump()
{
    if (!m_headersSent || m_socket->state() != QAbstractSocket::ConnectedState)
        return;
    while (m_reply && m_reply->bytesAvailable() > 0 && m_socket->bytesToWrite() < kMaxQueued)
        m_socket->write(m_reply->read(kChunk));
    if (m_upstreamDone && (!m_reply || m_reply->bytesAvailable() == 0))
        m_socket->disconnectFromHost();  // sends what is queued, then closes
}

void ProxyConnection::onFinished()
{
    m_upstreamDone = true;
    if (!m_headersSent) {
        fail(502, "Bad Gateway");
        return;
    }
    pump();
}

void ProxyConnection::fail(int status, const char *reason)
{
    if (m_reply) {
        m_reply->disconnect(this);
        m_reply->abort();
    }
    if (!m_headersSent) {
        m_socket->write("HTTP/1.0 " + QByteArray::number(status) + ' ' + reason
                        + "\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
        m_headersSent = true;
    }
    m_upstreamDone = true;
    m_socket->disconnectFromHost();
}

void ProxyConnection::close()
{
    if (m_reply) {
        m_reply->disconnect(this);
        m_reply->abort();
        m_reply->deleteLater();
    }
    m_socket->disconnect(this);
    deleteLater();  // the socket is our child
}
