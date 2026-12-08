// Network manager for all QML networking (XMLHttpRequest and Image), installed through
// QDeclarativeEngine::setNetworkAccessManagerFactory().
//
// 1. Certificate pinning for the RELAY ONLY (trust on first use). The relay uses a
//    self-signed certificate: the first time the app talks to the configured relay
//    host:port over HTTPS it remembers that certificate's SHA-1 fingerprint, and from
//    then on accepts ONLY that certificate there. A different certificate (someone
//    intercepting) makes every request fail instead of leaking the relay key.
//    Every other host gets normal CA validation and no exceptions: a certificate error
//    there is a failed request, never a new pin.
// 2. Direct mode: https requests to slack.com get the Slack session headers (Bearer token,
//    `d` cookie, a browser User-Agent) that QML's XMLHttpRequest may not set, and the `d`
//    cookie of a sign-in answer is handed to Native. No other host ever sees them, and the
//    cookie jar keeps no Slack cookies (they would be sent twice, or after sign-out).

#ifndef SYMBSLACK_PINNING_H
#define SYMBSLACK_PINNING_H

#include <QtCore/QCryptographicHash>
#include <QtCore/QSettings>
#include <QtDeclarative/QDeclarativeNetworkAccessManagerFactory>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkCookieJar>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>
#include <QtNetwork/QSslCertificate>
#include <QtNetwork/QSslConfiguration>
#include <QtNetwork/QSslError>

#include "native/native.h"

class NoSlackCookieJar : public QNetworkCookieJar
{
public:
    explicit NoSlackCookieJar(QObject *parent = 0) : QNetworkCookieJar(parent) {}
    QList<QNetworkCookie> cookiesForUrl(const QUrl &url) const
    {
        return Native::isSlackHost(url) ? QList<QNetworkCookie>() : QNetworkCookieJar::cookiesForUrl(url);
    }
    bool setCookiesFromUrl(const QList<QNetworkCookie> &cookies, const QUrl &url)
    {
        return Native::isSlackHost(url) ? false : QNetworkCookieJar::setCookiesFromUrl(cookies, url);
    }
};

class PinningNetworkAccessManager : public QNetworkAccessManager
{
    Q_OBJECT
public:
    explicit PinningNetworkAccessManager(QObject *parent = 0)  // NOSONAR
        : QNetworkAccessManager(parent)
    {
        setCookieJar(new NoSlackCookieJar(this));
        connect(this, SIGNAL(sslErrors(QNetworkReply*, QList<QSslError>)),
                this, SLOT(checkPin(QNetworkReply*, QList<QSslError>)));
    }

protected:
    QNetworkReply *createRequest(Operation op, const QNetworkRequest &original, QIODevice *data)
    {
        if (!Native::isSlackHost(original.url()))
            return QNetworkAccessManager::createRequest(op, original, data);
        QNetworkRequest req(original);
        const QList<QPair<QByteArray, QByteArray> > headers = Native::slackHeaders();
        // why: no range-for before C++11
        for (int i = 0; i < headers.size(); ++i)  // NOSONAR
            req.setRawHeader(headers.at(i).first, headers.at(i).second);   // ours win
        QNetworkReply *reply = QNetworkAccessManager::createRequest(op, req, data);
        connect(reply, SIGNAL(metaDataChanged()), this, SLOT(slackMetaData()));
        return reply;
    }

private slots:
    // why: Qt slot, kept non-const like the class's other slots
    void slackMetaData()  // NOSONAR
    {
        Native::noteSlackCookies(qobject_cast<QNetworkReply *>(sender()));
    }

    void checkPin(QNetworkReply *reply, const QList<QSslError> &)
    {
        const QUrl url = reply->url();
        if (!Native::isRelayHost(url.host(), url.port(443)))
            return;  // not the relay: leave the errors in place, the request fails
        const QSslCertificate cert = reply->sslConfiguration().peerCertificate();
        if (cert.isNull())
            return;
        // Qt 4's QCryptographicHash has no SHA-256; SHA-1 is fine here because an
        // attacker would need a second preimage of this exact certificate.
        const QString fingerprint = QString::fromLatin1(
            QCryptographicHash::hash(cert.toDer(), QCryptographicHash::Sha1).toHex());
        const QString key = QLatin1String("pins/") + url.host() + QLatin1Char('_')
                            + QString::number(url.port(443));

        QSettings settings;  // lives in the app's private directory on Symbian
        const QString pinned = settings.value(key).toString();
        if (pinned.isEmpty()) {
            settings.setValue(key, fingerprint);  // first use: remember it
            reply->ignoreSslErrors();
        } else if (pinned == fingerprint) {
            reply->ignoreSslErrors();
        }
        // else: mismatch. Do nothing, so Qt aborts the request.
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
