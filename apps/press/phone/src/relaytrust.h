// Networking for everything QML loads (XMLHttpRequest and Image). The public relay's certificate is
// self-signed and built into the app (certs/relay.crt), so it works without any root certificate on
// the phone. Only that certificate, on that host, is let through; everything else is checked as usual.
#ifndef SYMPRESS_RELAYTRUST_H
#define SYMPRESS_RELAYTRUST_H

#include <QtDeclarative/QDeclarativeNetworkAccessManagerFactory>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QSslCertificate>
#include <QtNetwork/QSslConfiguration>
#include <QtNetwork/QSslError>

class RelayNetwork : public QNetworkAccessManager
{
    Q_OBJECT
public:
    RelayNetwork(const QString &host, const QSslCertificate &certificate, QObject *parent)
        : QNetworkAccessManager(parent), m_host(host), m_certificate(certificate)
    {
        connect(this, SIGNAL(sslErrors(QNetworkReply*,QList<QSslError>)),
                this, SLOT(check(QNetworkReply*,QList<QSslError>)));
    }

private slots:
    void check(QNetworkReply *reply, const QList<QSslError> &)
    {
        if (!m_certificate.isNull() && reply->url().host().compare(m_host, Qt::CaseInsensitive) == 0
            && reply->sslConfiguration().peerCertificate() == m_certificate)
            reply->ignoreSslErrors();
    }

private:
    QString m_host;
    QSslCertificate m_certificate;
};

// The engine also asks from its picture loading thread, so this only hands out what it was made with.
class RelayNetworkFactory : public QDeclarativeNetworkAccessManagerFactory
{
public:
    RelayNetworkFactory(const QString &host, const QString &certificateFile) : m_host(host)
    {
        const QList<QSslCertificate> found = QSslCertificate::fromPath(certificateFile);
        if (!found.isEmpty())
            m_certificate = found.first();
    }
    QNetworkAccessManager *create(QObject *parent) { return new RelayNetwork(m_host, m_certificate, parent); }

private:
    QString m_host;
    QSslCertificate m_certificate;
};

#endif
