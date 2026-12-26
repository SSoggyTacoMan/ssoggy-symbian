#ifndef SYMSPOT_RELAYNET_H
#define SYMSPOT_RELAYNET_H

#include <QDeclarativeNetworkAccessManagerFactory>
#include <QHash>
#include <QList>
#include <QMutex>
#include <QSslError>
#include <QNetworkAccessManager>
#include <QObject>
#include <QStringList>
#include <QTimer>
#include <QUrl>

class QNetworkSession;
class QUdpSocket;

// Where the relay is, the phone's pairing token, and the relay's pinned
// HTTPS certificate. Shared by every network access manager, including the
// ones QML creates in its image-loading thread, hence the mutex.
class RelayConfig
{
public:
    static RelayConfig &instance();
    void set(const QUrl &base, const QByteArray &token, const QByteArray &pin);
    bool matches(const QUrl &url, QByteArray *token) const;

    // HTTPS: the relay's certificate is self-signed, so Qt reports errors for
    // it. Accepted only from the paired relay when it is the pinned one, or
    // from the address being paired (before there is a pin). Every other
    // host keeps Qt's normal checks. Fingerprints are uppercase hex of the
    // certificate (DER): the pin is SHA-256 (64 digits). A pin from before
    // S9 is SHA-1 (40 digits); it still matches, and upgradedPin() then holds
    // the same certificate's SHA-256 so the phone can move the pin over.
    bool acceptCertificate(const QUrl &url, const QByteArray &sha1, const QByteArray &sha256);
    QByteArray upgradedPin() const;
    void setPairingTarget(const QUrl &url);
    QByteArray seenFingerprint(const QUrl &url) const;
    bool pinMismatch() const;

private:
    RelayConfig() : m_port(0), m_mismatch(false) {}
    static QString key(const QUrl &url);
    mutable QMutex m_lock;
    QString m_host;
    int m_port;
    QByteArray m_token;
    QByteArray m_pin;
    QString m_pairing;   // host:port being paired, or empty
    QHash<QString, QByteArray> m_seen;
    QByteArray m_upgrade;
    bool m_mismatch;
};

// Adds the pairing token to every request that goes to the relay, so QML's
// XMLHttpRequest and Image elements never have to carry it in URLs.
class RelayNam : public QNetworkAccessManager
{
    Q_OBJECT
public:
    explicit RelayNam(QObject *parent = 0);

protected:
    QNetworkReply *createRequest(Operation op, const QNetworkRequest &request,
                                 QIODevice *outgoingData);

private slots:
    void onSslErrors(QNetworkReply *reply, const QList<QSslError> &errors);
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
    Q_PROPERTY(QString pin READ pin WRITE setPin NOTIFY pinChanged)
    Q_PROPERTY(bool online READ online NOTIFY onlineChanged)
    Q_PROPERTY(bool discovering READ discovering NOTIFY discoveringChanged)

public:
    explicit RelayNet(QObject *parent = 0);

    QString base() const { return m_base; }
    void setBase(const QString &base);
    QString token() const { return QString::fromLatin1(m_token); }
    void setToken(const QString &token);
    QString pin() const { return QString::fromLatin1(m_pin); }
    void setPin(const QString &pin);
    bool online() const { return m_online; }
    bool discovering() const { return m_discovering; }

    // Open the WLAN connection (asks for an access point if the phone is
    // set to "always ask"), so sockets don't each trigger the prompt.
    Q_INVOKABLE void connectNetwork();
    // Broadcast "SYMSPOT?" and report every relay that answers.
    Q_INVOKABLE void discover();
    // "203.0.113.10" or "...:8801" -> "https://host:8801"; "...:8800" ->
    // "http://host:8800"; an explicit http:// or https:// is kept.
    Q_INVOKABLE QString normalize(const QString &address) const;
    // The certificate fingerprint last seen at an https address ("" if none).
    Q_INVOKABLE QString fingerprintFor(const QString &base) const;
    // The paired relay showed a different certificate than the pinned one.
    Q_INVOKABLE bool pinMismatch() const;
    // The SHA-256 pin for the certificate an old SHA-1 pin just matched, or "".
    Q_INVOKABLE QString upgradedPin() const;
    // Pairing with this address: accept its certificate before it is pinned.
    // "" when pairing ends.
    Q_INVOKABLE void setPairingTarget(const QString &base);

signals:
    void baseChanged();
    void tokenChanged();
    void pinChanged();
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
    QByteArray m_pin;
    bool m_online;
    bool m_discovering;
    int m_probes;
    QStringList m_seen;
    QNetworkSession *m_session;
    QUdpSocket *m_udp;
    QTimer m_probeTimer;
};

#endif
