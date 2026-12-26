// Trust on first use for the relay's self-signed certificate (relay/deploy/nginx-ao3.conf), and
// `relayTrust` for QML: which address may be pinned, the pinned fingerprint, and forgetting it.
//
// Only the configured relay host:port gets this. The first time the app talks to it over HTTPS it
// keeps the certificate's SHA-1 fingerprint, and from then on accepts only that certificate there.
// Every other host gets normal CA validation and no exceptions. (As apps/slack/phone/pinning.h.)

#ifndef SYMAO3_PINNING_H
#define SYMAO3_PINNING_H

#include <QtCore/QCryptographicHash>
#include <QtCore/QSettings>
#include <QtCore/QUrl>
#include <QtDeclarative/QDeclarativeNetworkAccessManagerFactory>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QSslCertificate>
#include <QtNetwork/QSslConfiguration>
#include <QtNetwork/QSslError>

class RelayTrust : public QObject
{
    Q_OBJECT
public:
    explicit RelayTrust(QObject *parent = 0) : QObject(parent), m_changed(false) {}  // NOSONAR

    // The address saved in Settings; its certificate may be pinned on first use. "" = none.
    Q_INVOKABLE void setRelayUrl(const QString &url)
    {
        const QUrl u(url);
        const bool https = u.scheme().compare(QLatin1String("https"), Qt::CaseInsensitive) == 0;
        const QString host = https ? u.host() : QString();
        const int port = https ? u.port(443) : 0;
        if (host != m_host || port != m_port)
            m_changed = false;
        m_host = host;
        m_port = port;
    }
    // The pinned fingerprint of that address, "" when none.
    Q_INVOKABLE QString fingerprint() const
    {
        return m_host.isEmpty() ? QString() : QSettings().value(key()).toString();
    }
    Q_INVOKABLE void forget()
    {
        if (!m_host.isEmpty())
            QSettings().remove(key());
        m_changed = false;
    }
    // True once the address answered with a certificate other than the pinned one.
    Q_INVOKABLE bool certificateChanged() const { return m_changed; }

    // True when `cert` may be accepted for `url` although no CA vouches for it.
    bool accept(const QUrl &url, const QSslCertificate &cert)
    {
        if (m_host.isEmpty() || cert.isNull() || url.host() != m_host || url.port(443) != m_port)
            return false;
        // Qt 4's QCryptographicHash has no SHA-256; SHA-1 is fine here because an attacker
        // would need a second preimage of this exact certificate.
        const QString got = QString::fromLatin1(
            QCryptographicHash::hash(cert.toDer(), QCryptographicHash::Sha1).toHex());
        QSettings settings;  // in the app's private directory on Symbian
        const QString pinned = settings.value(key()).toString();
        if (pinned.isEmpty())
            settings.setValue(key(), got);
        m_changed = !pinned.isEmpty() && pinned != got;
        return !m_changed;
    }

private:
    QString key() const
    {
        return QLatin1String("pins/") + m_host + QLatin1Char('_') + QString::number(m_port);
    }
    QString m_host;
    int m_port;
    bool m_changed;
};

class PinningNetworkAccessManager : public QNetworkAccessManager
{
    Q_OBJECT
public:
    PinningNetworkAccessManager(RelayTrust *trust, QObject *parent)
        : QNetworkAccessManager(parent), m_trust(trust)
    {
        connect(this, SIGNAL(sslErrors(QNetworkReply*, QList<QSslError>)),
                this, SLOT(checkPin(QNetworkReply*, QList<QSslError>)));
    }

private slots:
    void checkPin(QNetworkReply *reply, const QList<QSslError> &)
    {
        // Refused: leave the errors in place, so Qt aborts the request.
        if (m_trust->accept(reply->url(), reply->sslConfiguration().peerCertificate()))
            reply->ignoreSslErrors();
    }

private:
    RelayTrust *m_trust;
};

class PinningNetworkAccessManagerFactory : public QDeclarativeNetworkAccessManagerFactory
{
public:
    explicit PinningNetworkAccessManagerFactory(RelayTrust *trust) : m_trust(trust) {}
    QNetworkAccessManager *create(QObject *parent)
    {
        return new PinningNetworkAccessManager(m_trust, parent);
    }

private:
    RelayTrust *m_trust;
};

#endif
