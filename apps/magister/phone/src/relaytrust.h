// Networking for everything QML loads (XMLHttpRequest and Image) and for attachments. The public relay's certificate is
// self-signed and built into the app (certs/relay.crt), so it works without any root certificate on
// the phone. Only a certificate from that file, on that host, is let through; everything else is checked
// as usual. The file may hold two, so a new certificate can be shipped before the server switches.
#ifndef SYMMAGISTER_RELAYTRUST_H
#define SYMMAGISTER_RELAYTRUST_H

#include <QtCore/QtDebug>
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
    RelayNetwork(const QString &host, const QList<QSslCertificate> &certificates, QObject *parent)
        : QNetworkAccessManager(parent), m_host(host), m_certificates(certificates)
    {
        connect(this, SIGNAL(sslErrors(QNetworkReply*,QList<QSslError>)),
                this, SLOT(check(QNetworkReply*,QList<QSslError>)));
    }

private slots:
    void check(QNetworkReply *reply, const QList<QSslError> &)
    {
        const QSslCertificate peer = reply->sslConfiguration().peerCertificate();
        if (!peer.isNull() && reply->url().host().compare(m_host, Qt::CaseInsensitive) == 0 && m_certificates.contains(peer))
            reply->ignoreSslErrors();
        else
            qDebug("symmagister: certificate refused");    // the Qt 4 walk looks for this
    }

private:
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
