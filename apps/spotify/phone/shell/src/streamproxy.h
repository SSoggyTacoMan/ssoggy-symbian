#ifndef STREAMPROXY_H
#define STREAMPROXY_H

#include <QByteArray>
#include <QObject>
#include <QPointer>

class QNetworkAccessManager;
class QNetworkReply;
class QTcpServer;
class QTcpSocket;

// A tiny HTTP server on 127.0.0.1 for the phone's own media player.
//
// The MP3 option plays through Qt Mobility, which hands the URL to the
// phone's native player. That player can't check the relay's self-signed
// certificate or send the pairing token. So it fetches from this proxy
// instead, which forwards the request through Symspot's own network layer
// (token header, pinned HTTPS) and copies the audio back.
//
// Only the relay's stream path is forwarded, and only with a per-run secret
// in the URL, so other apps on the phone can't use it to reach the relay.
class StreamProxy : public QObject
{
    Q_OBJECT
public:
    explicit StreamProxy(QNetworkAccessManager *nam, QObject *parent = 0);

    // The local URL for a relay URL such as https://host:8801/v1/stream?fmt=mp3,
    // or "" if the proxy isn't running.
    Q_INVOKABLE QString local(const QString &relayUrl) const;

private slots:
    void onConnection();

private:
    QNetworkAccessManager *m_nam;
    QTcpServer *m_server;
    QByteArray m_secret;
};

// One proxied request: a local client socket and the relay reply.
class ProxyConnection : public QObject
{
    Q_OBJECT
public:
    ProxyConnection(QTcpSocket *socket, QNetworkAccessManager *nam,
                    const QByteArray &secret, QObject *parent);

private slots:
    void onRequestData();
    void onMetaData();
    void pump();
    void onFinished();
    void close();

private:
    void fail(int status, const char *reason);

    QTcpSocket *m_socket;
    QNetworkAccessManager *m_nam;
    QByteArray m_secret;
    QByteArray m_request;
    QPointer<QNetworkReply> m_reply;
    bool m_headersSent;
    bool m_upstreamDone;
};

#endif
