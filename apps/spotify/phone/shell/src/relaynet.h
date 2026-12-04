#ifndef SYMSPOT_RELAYNET_H
#define SYMSPOT_RELAYNET_H

#include <QDeclarativeNetworkAccessManagerFactory>
#include <QMutex>
#include <QNetworkAccessManager>
#include <QObject>
#include <QStringList>
#include <QTimer>
#include <QUrl>

class QNetworkSession;
class QUdpSocket;

// Where the relay is and the phone's pairing token. Shared by every network
// access manager, including the ones QML creates in its image-loading thread,
// hence the mutex.
class RelayConfig
{
public:
    static RelayConfig &instance();
    void set(const QUrl &base, const QByteArray &token);
    bool matches(const QUrl &url, QByteArray *token) const;

private:
    RelayConfig() {}
    mutable QMutex m_lock;
    QString m_host;
    int m_port;
    QByteArray m_token;
};

// Adds the pairing token to every request that goes to the relay, so QML's
// XMLHttpRequest and Image elements never have to carry it in URLs.
class RelayNam : public QNetworkAccessManager
{
    Q_OBJECT
public:
    explicit RelayNam(QObject *parent = 0) : QNetworkAccessManager(parent) {}

protected:
    QNetworkReply *createRequest(Operation op, const QNetworkRequest &request,
                                 QIODevice *outgoingData);
};

// QML's network access managers: token-adding, with a disk cache for covers.
class RelayNamFactory : public QDeclarativeNetworkAccessManagerFactory
{
public:
    explicit RelayNamFactory(const QString &cacheDir) : m_cacheDir(cacheDir), m_count(0) {}
    QNetworkAccessManager *create(QObject *parent);

private:
    QString m_cacheDir;
    QMutex m_lock;
    int m_count;
};

// QML-facing: the relay address and token, the WLAN connection, and
// finding the relay by broadcasting on the local network.
class RelayNet : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString base READ base WRITE setBase NOTIFY baseChanged)
    Q_PROPERTY(QString token READ token WRITE setToken NOTIFY tokenChanged)
    Q_PROPERTY(bool online READ online NOTIFY onlineChanged)
    Q_PROPERTY(bool discovering READ discovering NOTIFY discoveringChanged)

public:
    explicit RelayNet(QObject *parent = 0);

    QString base() const { return m_base; }
    void setBase(const QString &base);
    QString token() const { return QString::fromLatin1(m_token); }
    void setToken(const QString &token);
    bool online() const { return m_online; }
    bool discovering() const { return m_discovering; }

    // Open the WLAN connection (asks for an access point if the phone is
    // set to "always ask"), so sockets don't each trigger the prompt.
    Q_INVOKABLE void connectNetwork();
    // Broadcast "SYMSPOT?" and report every relay that answers.
    Q_INVOKABLE void discover();
    // "192.168.1.20", "192.168.1.20:8800" or "http://..." -> "http://host:port"
    Q_INVOKABLE QString normalize(const QString &address) const;

signals:
    void baseChanged();
    void tokenChanged();
    void onlineChanged();
    void discoveringChanged();
    void relayFound(const QString &url, const QString &name);

private slots:
    void onSessionState();
    void sendProbe();
    void readReplies();
    void stopDiscovery();

private:
    void publish();

    QString m_base;
    QByteArray m_token;
    bool m_online;
    bool m_discovering;
    int m_probes;
    QStringList m_seen;
    QNetworkSession *m_session;
    QUdpSocket *m_udp;
    QTimer m_probeTimer;
};

#endif
