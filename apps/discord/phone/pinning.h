// Network manager for all QML networking (XMLHttpRequest and Image), installed through
// QDeclarativeEngine::setNetworkAccessManagerFactory().
//
// 1. Certificate pinning for the RELAY ONLY. The relay uses a self-signed certificate.
//    The pin is the SHA-256 of the certificate's DER (hex), computed with the vendored
//    mbedtls (ra_sha256): Qt 4's QCryptographicHash has no SHA-256. The FIRST connection
//    no longer pins silently: the certificate is recorded as "pending" and the QML trust
//    dialog shows host, CN/issuer and the SHA-256 fingerprint; only the user's Trust stores
//    the pin. After that, ONLY the pinned certificate is accepted there — a different one
//    (someone intercepting) fails every request and is shown in the same dialog as "changed",
//    instead of leaking the relay key. Pins written by older versions (SHA-1, 40 hex chars)
//    are still read and migrated to SHA-256 on first match. Every other host (discord.com
//    in direct mode) gets normal CA validation and no exceptions: a certificate error there
//    is a failed request, never a new pin.
//
// 2. Direct mode: requests to discord.com get the browser-style headers QML's
//    XMLHttpRequest isn't allowed to set (User-Agent, Origin, Referer, Sec-*), from
//    Native::setDiscordHeaders().

#ifndef SYMBISCORD_PINNING_H
#define SYMBISCORD_PINNING_H

#include <QtCore/QCryptographicHash>
#include <QtCore/QSettings>
#include <QtCore/QStringList>
#include <QtDeclarative/QDeclarativeNetworkAccessManagerFactory>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>
#include <QtNetwork/QSslCertificate>
#include <QtNetwork/QSslConfiguration>
#include <QtNetwork/QSslError>

#include "native/native.h"
#include "native/racrypto.h"

// One name of a certificate: Qt 4.7 (the N8) gives a QString, Qt 4.8 and later a list.
static inline QString certNames(const QString &one) { return one; }
static inline QString certNames(const QStringList &many) { return many.join(QLatin1String(", ")); }

class PinningNetworkAccessManager : public QNetworkAccessManager
{
    Q_OBJECT
public:
    explicit PinningNetworkAccessManager(QObject *parent = 0)
        : QNetworkAccessManager(parent)
    {
        connect(this, SIGNAL(sslErrors(QNetworkReply*, QList<QSslError>)),
                this, SLOT(checkPin(QNetworkReply*, QList<QSslError>)));
    }

protected:
    QNetworkReply *createRequest(Operation op, const QNetworkRequest &original, QIODevice *data)
    {
        if (!Native::isDiscordHost(original.url().host()))
            return QNetworkAccessManager::createRequest(op, original, data);
        QNetworkRequest req(original);
        const QList<QPair<QByteArray, QByteArray> > headers = Native::discordHeaders();
        for (int i = 0; i < headers.size(); ++i) {
            if (!req.hasRawHeader(headers.at(i).first))
                req.setRawHeader(headers.at(i).first, headers.at(i).second);
        }
        return QNetworkAccessManager::createRequest(op, req, data);
    }

private slots:
    void checkPin(QNetworkReply *reply, const QList<QSslError> &)
    {
        const QUrl url = reply->url();
        if (!Native::isRelayHost(url.host(), url.port(443)))
            return;  // not the relay: leave the errors in place, the request fails
        const QSslCertificate cert = reply->sslConfiguration().peerCertificate();
        if (cert.isNull())
            return;
        // SHA-256 via the vendored mbedtls (Qt 4's QCryptographicHash has no SHA-256).
        unsigned char hash[32];
        const QByteArray der = cert.toDer();
        ra_sha256((const unsigned char *)der.constData(), (size_t)der.size(), hash);
        const QString sha256 = QString::fromLatin1(QByteArray((const char *)hash, 32).toHex());
        // SHA-1 only to read pins written by older versions, which migrate on first match.
        const QString sha1 = QString::fromLatin1(
            QCryptographicHash::hash(der, QCryptographicHash::Sha1).toHex());
        const QString key = QLatin1String("pins/") + url.host().toLower() + QLatin1Char('_')
                            + QString::number(url.port(443));

        QSettings settings;  // lives in the app's private directory on Symbian
        const QString pinned = settings.value(key).toString();
        if (pinned == sha256) {
            reply->ignoreSslErrors();
        } else if (pinned.length() == 40 && pinned == sha1) {
            settings.setValue(key, sha256);  // old SHA-1 pin matched: migrate to SHA-256
            reply->ignoreSslErrors();
        } else if (pinned.isEmpty()) {
            // First contact: no silent trust. The request fails for now; the trust dialog
            // (Native::pendingCertInfo / certificateSeen) decides whether this cert is pinned.
            const QString cn = certNames(cert.subjectInfo(QSslCertificate::CommonName));
            const QString issuer = certNames(cert.issuerInfo(QSslCertificate::CommonName));
            Native::noteCertSeen(url.host(), url.port(443), cn, issuer,
                                 sha256.toLatin1(), QLatin1String("new"));
        } else {
            // A different certificate than the pinned one: fail, and let the UI say why.
            Native::notePinMismatch(url.host(), url.port(443));
            const QString cn = certNames(cert.subjectInfo(QSslCertificate::CommonName));
            const QString issuer = certNames(cert.issuerInfo(QSslCertificate::CommonName));
            Native::noteCertSeen(url.host(), url.port(443), cn, issuer,
                                 sha256.toLatin1(), QLatin1String("changed"));
        }
    }
};

class PinningNetworkAccessManagerFactory : public QDeclarativeNetworkAccessManagerFactory
{
public:
    QNetworkAccessManager *create(QObject *parent)
    {
        return new PinningNetworkAccessManager(parent);
    }
};

#endif
