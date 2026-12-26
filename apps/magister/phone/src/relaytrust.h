// Networking for everything QML loads (XMLHttpRequest and Image) and for attachments. The public relay's certificate is
// self-signed and built into the app (certs/relay.crt), so it works without any root certificate on
// the phone. On that host only a certificate from that file is let through; every other host is checked
// as usual. The file may hold two, so a new certificate can be shipped before the server switches.
#ifndef SYMMAGISTER_RELAYTRUST_H
#define SYMMAGISTER_RELAYTRUST_H

#include <QtCore/QtDebug>
#include <QtDeclarative/QDeclarativeNetworkAccessManagerFactory>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>
#include <QtNetwork/QSslCertificate>
#include <QtNetwork/QSslConfiguration>
#include <QtNetwork/QSslError>

class RelayNetwork : public QNetworkAccessManager
{
    Q_OBJECT
public:
    RelayNetwork(const QString &host, const QList<QSslCertificate> &certificates, QObject *parent)
        : QNetworkAccessManager(parent), m_host(host), m_certificates(certificates)
    {
        connect(this, SIGNAL(sslErrors(QNetworkReply*,QList<QSslError>)),
                this, SLOT(check(QNetworkReply*,QList<QSslError>)));
    }

protected:
    // For the public relay no other authority counts, not even one this phone knows.
    QNetworkReply *createRequest(Operation operation, const QNetworkRequest &request, QIODevice *data)
    {
        if (!isRelay(request.url()))
            return QNetworkAccessManager::createRequest(operation, request, data);
        QNetworkRequest pinned(request);
        QSslConfiguration ssl = pinned.sslConfiguration();
        ssl.setCaCertificates(m_certificates);
        pinned.setSslConfiguration(ssl);
        return QNetworkAccessManager::createRequest(operation, pinned, data);
    }

private slots:
    void check(QNetworkReply *reply, const QList<QSslError> &)
    {
        const QSslCertificate peer = reply->sslConfiguration().peerCertificate();
        if (!peer.isNull() && isRelay(reply->url()) && m_certificates.contains(peer))
            reply->ignoreSslErrors();
        else
            qDebug("symmagister: certificate refused");    // the Qt 4 walk looks for this
    }

private:
    bool isRelay(const QUrl &url) const { return url.host().compare(m_host, Qt::CaseInsensitive) == 0; }

    QString m_host;
    QList<QSslCertificate> m_certificates;
};

// The engine also asks from its picture loading thread, so this only hands out what it was made with.
class RelayNetworkFactory : public QDeclarativeNetworkAccessManagerFactory
{
public:
    RelayNetworkFactory(const QString &host, const QString &certificateFile)
        : m_host(host), m_certificates(QSslCertificate::fromPath(certificateFile)) {}
    QNetworkAccessManager *create(QObject *parent) { return new RelayNetwork(m_host, m_certificates, parent); }

private:
    QString m_host;
    QList<QSslCertificate> m_certificates;
};

#endif
