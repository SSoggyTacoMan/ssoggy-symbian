// `PairServer`: direct-mode sign-in from another device. Typing an xoxc- token (or pasting an
// SSO redirect) on a Nokia keyboard is miserable, so the phone briefly serves one tiny web page
// on its Wi-Fi address; a computer or another phone on the same network opens it, the person
// types or pastes there, and the page's form posts the result back to this phone.
//
//  - Only while the sign-in page's "pair" view is open: start() listens, stop() (or success,
//    expiry, too many wrong codes) closes the socket. It never listens otherwise.
//  - Only on the phone's own private IPv4 address (10/8, 172.16/12, 192.168/16) and a random
//    port, never on all interfaces; connections from non-private peers are dropped.
//  - The address is just http://ip:port (owner decision: no code to type). Anyone on the same
//    network who finds the port while it is open can use the page; it expires after ten minutes.
//    A POST from another web site is refused (Origin check), and the phone asks the owner to
//    confirm whatever arrives before using it (LoginPage.qml).
//  - SSO: the page links to /sso, and each click asks Slack for a new sign-in request (a SAML
//    request can only be used once).
//  - The page is plain HTTP: Qt 4.7 on Symbian has no way to serve a certificate a browser would
//    trust. The sign-in page says so; it is meant for a home network. Nothing is logged.
//  - Nothing is stored here. A received session is handed to QML through `received`, which
//    passes it to direct.js, like a token typed into the phone.

#ifndef SYMBSLACK_PAIR_H
#define SYMBSLACK_PAIR_H

#include <QtCore/QByteArray>
#include <QtCore/QHash>
#include <QtCore/QList>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QString>
#include <QtNetwork/QHostAddress>
#include <QtNetwork/QTcpSocket>

class QTcpServer;
class QTimer;

class PairServer : public QObject
{
    Q_OBJECT
public:
    explicit PairServer(QObject *parent = 0);
    ~PairServer();

    // Starts listening. Returns the address to open ("http://192.168.1.20:50123"), or ""
    // when the phone has no private Wi-Fi address, has no entropy, or can't listen.
    // `team` names the workspace on the page; `sso` adds the single sign-on steps.
    QString start(const QString &team, bool sso);
    // The answer to ssoRequested(): a fresh https sign-in address, or "" when there is none.
    void ssoUrl(const QString &url);
    void stop();
    bool active() const;
    // The sign-in page is mid-request: a submission now is refused (409).
    void setBusy(bool busy) { m_busy = busy; }

    // The phone's private IPv4 address, or a null address when it has none.
    static QHostAddress lanAddress();
    // 10/8, 172.16/12, 192.168/16 (and nothing else): what a home network uses.
    static bool isPrivateV4(const QHostAddress &a);

signals:
    // kind "token": a = xoxc- token, b = d cookie. kind "sso": a = the ul-slack:// address, b = "".
    void received(const QString &kind, const QString &a, const QString &b);
    // The server closed on its own: "expired".
    void ended(const QString &reason);
    // A browser is waiting on /sso: fetch a new sign-in address and hand it to ssoUrl().
    void ssoRequested();

private slots:
    void onConnection();
    void onReadyRead();
    void onSocketDestroyed(QObject *s);
    void onExpired();

private:
    QTcpServer *m_server;
    QTimer *m_ttl;
    QString m_team;
    bool m_sso;
    bool m_busy;
    QList<QPointer<QTcpSocket> > m_ssoWaiting;   // browsers waiting for a fresh sign-in address
    QHash<QObject *, QByteArray> m_buf;   // per open connection: what it has sent so far

    void reply(QTcpSocket *s, int status, const QString &html);
    void handle(QTcpSocket *s, const QByteArray &method, const QByteArray &path,
                const QByteArray &origin, const QByteArray &body);
    QString page(const QString &error) const;
    QString address() const;
    void close(const QString &reason);
};

#endif
