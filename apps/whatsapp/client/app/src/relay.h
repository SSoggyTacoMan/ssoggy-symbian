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
    // QSslSocket::supportsSsl(): false means no TLS at all on this phone (Device Check, plain-HTTP relays only).
    Q_PROPERTY(bool sslSupported READ sslSupported CONSTANT)
    // "" when all is well; "new": the relay shows a certificate this phone has not trusted yet (ask, trustSeen());
    // "changed": it shows a different certificate from the pinned one (warn; forgetCertificate() to start over).
    Q_PROPERTY(QString certProblem READ certProblem NOTIFY certificateEvent)
    Q_PROPERTY(QString seenCertText READ seenCertText NOTIFY certificateEvent)
    // Protocol level of the relay (/health "proto"); 2+ on plain http means requests are signed, the key not sent.
    Q_PROPERTY(int relayProto READ relayProto WRITE setRelayProto NOTIFY changed)
    Q_PROPERTY(bool signsRequests READ signsRequests NOTIFY changed)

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
    bool sslSupported() const;
    QString certProblem() const;
    // The full SHA-256 fingerprint of the certificate behind certProblem, in four lines of eight pairs.
    QString seenCertText() const;
    // Trust the certificate the relay showed (certProblem "new"); pinned from now on.
    Q_INVOKABLE void trustSeen();
    // Forget the pinned certificate: the next connection asks again (Settings > Server).
    Q_INVOKABLE void forgetCertificate();
    int relayProto() const;
    void setRelayProto(int proto);
    bool signsRequests() const;
    // The relay's clock: signed requests carry the relay's time, whatever this phone's clock says.
    // healthNonce() goes in /health?n=; acceptRelayTime() takes /health's time only when time_sig
    // proves it came from the relay that knows our key (a man in the middle cannot move our clock and
    // collect requests signed for later). Over https (no signing) the time is not needed: ignored.
    Q_INVOKABLE QString healthNonce();
    Q_INVOKABLE bool acceptRelayTime(double relayTime, const QString &timeSig);

    // "192.168.1.10:8080" -> "http://192.168.1.10:8080"; "symchat.ssoggy.com" -> "https://symchat.ssoggy.com:9445"
    // (no port: the TLS proxy port; port 443/9445: https); empty when unusable.
    Q_INVOKABLE QString normalize(const QString &address) const;
    // Empty key keeps the stored one.
    Q_INVOKABLE void save(const QString &address, const QString &key);
    // Test a candidate address/key before saving: the NAM uses these while set.
    Q_INVOKABLE void setPending(const QString &address, const QString &key);
    Q_INVOKABLE void clearPending();

    // Thread-safe: called from the QML image loader threads. *sign: sign the request instead of
    // sending the key (plain http to a relay that knows signed requests).
    static bool keyFor(const QUrl &url, QByteArray *key, bool *sign = 0);
    // HTTPS with the relay's self-signed certificate: the certificate accepted while testing the
    // address on the welcome screen, or the one the user trusted in the dialog, then only that one.
    // sha256/sha1: hex digests of the certificate (DER); sha1 only to carry over pins from before 1.2.
    static bool acceptCertificate(const QUrl &url, const QByteArray &sha256, const QByteArray &sha1);
    // X-Belle-* headers for a signed request (signing.py on the relay).
    static void signRequest(QNetworkRequest *req, const QByteArray &method, const QByteArray &key, const QByteArray &body);
    // hex HMAC-SHA256(sign secret, "symchat-time\n" time "\n" nonce): signing.time_proof on the relay.
    static QByteArray timeProof(const QByteArray &key, qint64 relayTime, const QByteArray &nonce);

signals:
    void changed();
    void certificateEvent();

private slots:
    void onCertificateEvent();

private:
    void publish();
    QString m_address;
    QString m_key;
    QString m_movedFromUrl;
    QString m_movedFromTag;
    bool m_notifications;
    bool m_vibrate;
    bool m_tone;
    int m_proto;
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
