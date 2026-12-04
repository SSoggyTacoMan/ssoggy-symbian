#ifndef RELAY_H
#define RELAY_H

#include <QObject>
#include <QString>
#include <QUrl>
#include <QNetworkAccessManager>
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
    Q_PROPERTY(bool notifications READ notifications WRITE setNotifications NOTIFY changed)
    Q_PROPERTY(bool vibrate READ vibrate WRITE setVibrate NOTIFY changed)
    Q_PROPERTY(QString version READ version CONSTANT)

public:
    explicit Config(QObject *parent = 0);

    QString relayUrl() const;
    QString address() const;
    bool configured() const;
    QString keyHint() const;
    bool notifications() const;
    void setNotifications(bool on);
    bool vibrate() const;
    void setVibrate(bool on);
    QString version() const;

    // "192.168.1.10:8080" -> "http://192.168.1.10:8080"; empty when unusable.
    Q_INVOKABLE QString normalize(const QString &address) const;
    // Empty key keeps the stored one.
    Q_INVOKABLE void save(const QString &address, const QString &key);
    // Test a candidate address/key before saving: the NAM uses these while set.
    Q_INVOKABLE void setPending(const QString &address, const QString &key);
    Q_INVOKABLE void clearPending();

    // Thread-safe: called from the QML image loader threads.
    static bool keyFor(const QUrl &url, QByteArray *key);

signals:
    void changed();

private:
    void publish();
    QString m_address;
    QString m_key;
    bool m_notifications;
    bool m_vibrate;
};

class RelayNam : public QNetworkAccessManager
{
    Q_OBJECT
public:
    explicit RelayNam(QObject *parent = 0, bool diskCache = true);
protected:
    QNetworkReply *createRequest(Operation op, const QNetworkRequest &req, QIODevice *outgoingData);
};

class RelayNamFactory : public QDeclarativeNetworkAccessManagerFactory
{
public:
    QNetworkAccessManager *create(QObject *parent);
};

#endif
