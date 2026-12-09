// `PairServer`: direct-mode sign-in from another device. Typing an xoxc- token (or pasting an
// SSO redirect) on a Nokia keyboard is miserable, so the phone briefly serves one tiny web page
// on its Wi-Fi address; a computer or another phone on the same network opens it, the person
// types or pastes there, and the page's form posts the result back to this phone.
//
//  - Only while the sign-in page's "pair" view is open: start() listens, stop() (or success,
//    expiry, too many wrong codes) closes the socket. It never listens otherwise.
//  - Only on the phone's own private IPv4 address (10/8, 172.16/12, 192.168/16) and a random
//    port, never on all interfaces; connections from non-private peers are dropped.
//  - The address carries a one-time code (6 characters from the OS entropy source) as its path.
//    The code is single-use: after each well-formed submission it is replaced by one never issued
//    before in this session (a retry needs the new address, shown on the phone). Five wrong paths close the server; it expires after ten minutes.
//  - The page is plain HTTP: Qt 4.7 on Symbian has no way to serve a certificate a browser would
//    trust. The sign-in page says so; it is meant for a home network. Nothing is logged.
//  - Nothing is stored here. A received session is handed to QML through `received`, which
//    passes it to direct.js, like a token typed into the phone.

#ifndef SYMBSLACK_PAIR_H
#define SYMBSLACK_PAIR_H

#include <QtCore/QByteArray>
#include <QtCore/QHash>
#include <QtCore/QObject>
#include <QtCore/QStringList>
#include <QtCore/QString>
#include <QtNetwork/QHostAddress>

class QTcpServer;
class QTcpSocket;
class QTimer;

class PairServer : public QObject
{
    Q_OBJECT
public:
    explicit PairServer(QObject *parent = 0);
    ~PairServer();

    // Starts listening. Returns the address to open ("http://192.168.1.20:50123/K7Q2XD"), or ""
    // when the phone has no private Wi-Fi address, has no entropy, or can't listen.
    // `team` names the workspace on the page; `ssoUrl` (https only) adds the SSO steps.
    QString start(const QString &team, const QString &ssoUrl);
    void stop();
    bool active() const;
    // The sign-in page is mid-request: a submission now is refused (409) and does not use up the code.
    void setBusy(bool busy) { m_busy = busy; }

    // The phone's private IPv4 address, or a null address when it has none.
    static QHostAddress lanAddress();
    // 10/8, 172.16/12, 192.168/16 (and nothing else): what a home network uses.
    static bool isPrivateV4(const QHostAddress &a);

signals:
    // kind "token": a = xoxc- token, b = d cookie. kind "sso": a = the ul-slack:// address, b = "".
    void received(const QString &kind, const QString &a, const QString &b);
    // The server closed on its own: "expired", "attempts" or "entropy".
    void ended(const QString &reason);
    // The code is single-use: after each submission the address changes (and the old one stops working).
    void addressChanged(const QString &url);

private slots:
    void onConnection();
    void onReadyRead();
    void onSocketDestroyed(QObject *s);
    void onExpired();

private:
    QTcpServer *m_server;
    QTimer *m_ttl;
    QString m_code;
    QString m_team;
    QString m_ssoUrl;
    int m_wrong;
    bool m_busy;
    QStringList m_used;                 // every code issued since start(): none is ever issued twice
    QHash<QObject *, QByteArray> m_buf;   // per open connection: what it has sent so far

    void reply(QTcpSocket *s, int status, const QString &html);
    void handle(QTcpSocket *s, const QByteArray &method, const QByteArray &path, const QByteArray &body);
    QString page(const QString &error) const;
    QString newCode();
    QString freshCode();
    void failClosed(QTcpSocket *s);
    void keepForReply(QTcpSocket *s);
    QString address() const;
    bool rotate();
    bool codeMatches(const QByteArray &path) const;
    void close(const QString &reason);
};

#endif
