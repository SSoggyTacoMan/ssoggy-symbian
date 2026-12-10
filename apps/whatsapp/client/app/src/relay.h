#ifndef RELAY_H
#define RELAY_H

#include <QObject>
#include <QString>
#include <QUrl>
#include <QList>
#include <QNetworkAccessManager>
#include <QSslError>
#include <QDeclarativeNetworkAccessManagerFactory>

// Relay address + personal key, stored in QSettings. The key never goes into a URL:
// RelayNam adds it as the X-Api-Key header to requests for the relay host only.
class Config : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString relayUrl READ relayUrl NOTIFY changed)
    Q_PROPERTY(QString address READ address NOTIFY changed)
    Q_PROPERTY(bool configured READ configured NOTIFY changed)
    Q_PROPERTY(QString keyHint READ keyHint NOTIFY changed)
    Q_PROPERTY(QString accountTag READ accountTag NOTIFY changed)
    Q_PROPERTY(bool notifications READ notifications WRITE setNotifications NOTIFY changed)
    Q_PROPERTY(bool vibrate READ vibrate WRITE setVibrate NOTIFY changed)
    Q_PROPERTY(bool tone READ tone WRITE setTone NOTIFY changed)
    Q_PROPERTY(QString version READ version CONSTANT)
    Q_PROPERTY(QString certHint READ certHint NOTIFY changed)
    Q_PROPERTY(QString defaultServer READ defaultServer CONSTANT)
    Q_PROPERTY(QString movedFromUrl READ movedFromUrl)
    Q_PROPERTY(QString movedFromTag READ movedFromTag)

public:
    explicit Config(QObject *parent = 0);

    QString relayUrl() const;
    QString address() const;
    bool configured() const;
    QString keyHint() const;
    QString accountTag() const;
    bool notifications() const;
    void setNotifications(bool on);
    bool vibrate() const;
    void setVibrate(bool on);
    bool tone() const;
    void setTone(bool on);
    QString version() const;
    QString defaultServer() const;
    // Set while a move off the old server name is unfinished: the address and account tag it had.
    QString movedFromUrl() const;
    QString movedFromTag() const;
    // main.qml has moved everything it kept under them.
    Q_INVOKABLE void moveDone();
    // Short form of the pinned server certificate ("" for plain http or not yet seen).
    QString certHint() const;
    // The certificate seen during the last test of a candidate address (setPending).
    Q_INVOKABLE QString pendingCertHint() const;

    // "192.168.1.10:8080" -> "http://192.168.1.10:8080"; "symchat.ssoggy.com" -> "https://symchat.ssoggy.com:9445"
    // (no port: the TLS proxy port; port 443/9445: https); empty when unusable.
    Q_INVOKABLE QString normalize(const QString &address) const;
    // Empty key keeps the stored one.
    Q_INVOKABLE void save(const QString &address, const QString &key);
    // Test a candidate address/key before saving: the NAM uses these while set.
    Q_INVOKABLE void setPending(const QString &address, const QString &key);
    Q_INVOKABLE void clearPending();

    // Thread-safe: called from the QML image loader threads.
    static bool keyFor(const QUrl &url, QByteArray *key);
    // HTTPS with the relay's self-signed certificate: trust the first certificate seen for the
    // relay (while testing it on the welcome screen, or on first use), then only that one.
    static bool acceptCertificate(const QUrl &url, const QByteArray &fingerprint);

signals:
    void changed();

private:
    void publish();
    QString m_address;
    QString m_key;
    QString m_movedFromUrl;
    QString m_movedFromTag;
    bool m_notifications;
    bool m_vibrate;
    bool m_tone;
};

class RelayNam : public QNetworkAccessManager
{
    Q_OBJECT
public:
    explicit RelayNam(QObject *parent = 0, bool diskCache = true);
protected:
    QNetworkReply *createRequest(Operation op, const QNetworkRequest &req, QIODevice *outgoingData);
private slots:
    void onSslErrors(QNetworkReply *reply, const QList<QSslError> &errors);
};

class RelayNamFactory : public QDeclarativeNetworkAccessManagerFactory
{
public:
    QNetworkAccessManager *create(QObject *parent);
};

#endif
