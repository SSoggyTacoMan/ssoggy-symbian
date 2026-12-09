#include "pair.h"

#include <QtCore/QList>
#include <QtCore/QTimer>
#include <QtCore/QUrl>
#include <QtNetwork/QNetworkAddressEntry>
#include <QtNetwork/QNetworkInterface>
#include <QtNetwork/QTcpServer>
#include <QtNetwork/QTcpSocket>

static const int kTtlMs = 10 * 60 * 1000;
static const int kConnectionMs = 35 * 1000;     // longer than the 30 s a fresh SSO link may take
static const int kMaxRequest = 10000;           // headers + the form; a session is well under 3 KB
static const int kMaxClients = 8;               // live connections at once, not only the queued ones
static const int kMaxToken = 400;
static const int kMaxCookie = 2000;
static const int kMaxRedirect = 4000;

static QString escapeHtml(const QString &s)
{
    QString out;
    out.reserve(s.length());
    for (int i = 0; i < s.length(); ++i) {
        const QChar c = s.at(i);
        if (c == QLatin1Char('&')) out += QLatin1String("&amp;");
        else if (c == QLatin1Char('<')) out += QLatin1String("&lt;");
        else if (c == QLatin1Char('>')) out += QLatin1String("&gt;");
        else if (c == QLatin1Char('"')) out += QLatin1String("&quot;");
        else if (c == QLatin1Char('\'')) out += QLatin1String("&#39;");
        else out += c;
    }
    return out;
}

// application/x-www-form-urlencoded value for `key`; "" when absent.
static QString formValue(const QByteArray &body, const char *key)
{
    const QList<QByteArray> parts = body.split('&');
    const QByteArray want = QByteArray(key) + '=';
    for (int i = 0; i < parts.size(); ++i) {
        if (parts.at(i).startsWith(want)) {
            QByteArray v = parts.at(i).mid(want.size());
            v.replace('+', ' ');
            return QUrl::fromPercentEncoding(v).trimmed();
        }
    }
    return QString();
}

PairServer::PairServer(QObject *parent)
    : QObject(parent), m_server(0), m_ttl(new QTimer(this)), m_sso(false), m_busy(false)  // NOSONAR
{
    m_ttl->setSingleShot(true);
    connect(m_ttl, SIGNAL(timeout()), this, SLOT(onExpired()));
}

PairServer::~PairServer()
{
    stop();
}

bool PairServer::active() const
{
    return m_server != 0;
}

bool PairServer::isPrivateV4(const QHostAddress &a)
{
    if (a.protocol() != QAbstractSocket::IPv4Protocol)
        return false;
    const quint32 v = a.toIPv4Address();
    return (v >> 24) == 10                  // 10.0.0.0/8
        || (v >> 20) == 0xAC1               // 172.16.0.0/12
        || (v >> 16) == 0xC0A8;             // 192.168.0.0/16
}

QHostAddress PairServer::lanAddress()
{
    // 192.168/16 first: it is what a home router hands out. A mobile bearer's 10.x address
    // is the last resort (the page then simply isn't reachable from the computer).
    QHostAddress best;
    int bestRank = 99;
    const QList<QNetworkInterface> all = QNetworkInterface::allInterfaces();
    for (int i = 0; i < all.size(); ++i) {
        const QNetworkInterface &ni = all.at(i);
        if (!(ni.flags() & QNetworkInterface::IsUp) || (ni.flags() & QNetworkInterface::IsLoopBack))
            continue;
        const QList<QNetworkAddressEntry> entries = ni.addressEntries();
        for (int j = 0; j < entries.size(); ++j) {
            const QHostAddress a = entries.at(j).ip();
            if (!isPrivateV4(a))
                continue;
            const quint32 v = a.toIPv4Address();
            const int rank = (v >> 16) == 0xC0A8 ? 0 : (v >> 20) == 0xAC1 ? 1 : 2;
            if (rank < bestRank) {
                best = a;
                bestRank = rank;
            }
        }
    }
    return best;
}

QString PairServer::start(const QString &team, bool sso)
{
    stop();
    const QHostAddress addr = lanAddress();
    if (addr.isNull())
        return QString();
    m_server = new QTcpServer(this);
    m_server->setMaxPendingConnections(8);
    // Port 0: the OS picks one, so the address isn't a fixed target for a scan.
    if (!m_server->listen(addr, 0)) {
        delete m_server;
        m_server = 0;
        return QString();
    }
    connect(m_server, SIGNAL(newConnection()), this, SLOT(onConnection()));
    m_busy = false;
    m_team = team;
    m_sso = sso;
    m_ttl->start(kTtlMs);
    return address();
}

QString PairServer::address() const
{
    // why: plain HTTP on purpose, a browser-trusted certificate for a LAN address is impossible here (pair.h)
    return QLatin1String("http://") + m_server->serverAddress().toString() + QLatin1Char(':')  // NOSONAR
         + QString::number(m_server->serverPort());
}

void PairServer::stop()
{
    m_ttl->stop();
    if (m_server) {
        m_server->close();
        m_server->deleteLater();
        m_server = 0;
    }
    // Open connections are cut: nothing may still be talking to a stopped pairing.
    const QList<QObject *> open = m_buf.keys();
    m_buf.clear();
    for (int i = 0; i < open.size(); ++i) {
        open.at(i)->disconnect(this);
        QTcpSocket *s = qobject_cast<QTcpSocket *>(open.at(i));
        if (s) s->abort();
        open.at(i)->deleteLater();
    }
    m_ssoWaiting.clear();
}

void PairServer::close(const QString &reason)
{
    stop();
    emit ended(reason);
}

void PairServer::onExpired()
{
    close(QLatin1String("expired"));
}

void PairServer::onConnection()
{
    while (m_server && m_server->hasPendingConnections()) {
        QTcpSocket *s = m_server->nextPendingConnection();
        if (!s)
            break;
        if (!isPrivateV4(s->peerAddress())) {       // only the local network may talk to this
            s->abort();
            s->deleteLater();
            continue;
        }
        if (m_buf.size() >= kMaxClients) {          // the queue cap doesn't count accepted sockets
            s->abort();
            s->deleteLater();
            continue;
        }
        s->setReadBufferSize(kMaxRequest + 1);
        m_buf.insert(s, QByteArray());
        connect(s, SIGNAL(readyRead()), this, SLOT(onReadyRead()));
        connect(s, SIGNAL(disconnected()), s, SLOT(deleteLater()));
        connect(s, SIGNAL(destroyed(QObject *)), this, SLOT(onSocketDestroyed(QObject *)));
        QTimer::singleShot(kConnectionMs, s, SLOT(deleteLater()));
    }
}

void PairServer::onSocketDestroyed(QObject *s)
{
    m_buf.remove(s);
}

void PairServer::onReadyRead()
{
    QTcpSocket *s = qobject_cast<QTcpSocket *>(sender());
    if (!s || !m_buf.contains(s))
        return;
    QByteArray &buf = m_buf[s];
    // Never buffer past the limit: take at most one byte more than allowed, to see the overflow.
    const qint64 room = (qint64)kMaxRequest + 1 - buf.size();
    if (room > 0)
        buf += s->read(room);
    if (buf.size() > kMaxRequest) {
        reply(s, 413, QString());
        return;
    }
    const int headEnd = buf.indexOf("\r\n\r\n");
    if (headEnd < 0)
        return;                                     // the rest of the headers is still coming
    const QByteArray head = buf.left(headEnd);
    const int lineEnd = head.indexOf("\r\n");
    const QList<QByteArray> request = (lineEnd < 0 ? head : head.left(lineEnd)).split(' ');
    if (request.size() < 2) {
        reply(s, 400, QString());
        return;
    }
    int length = 0;
    QByteArray origin;
    const QList<QByteArray> lines = head.split('\n');
    for (int i = 1; i < lines.size(); ++i) {
        const QByteArray line = lines.at(i).trimmed().toLower();
        if (line.startsWith("content-length:"))
            length = line.mid(15).trimmed().toInt();
        else if (line.startsWith("origin:"))
            origin = line.mid(7).trimmed();
    }
    if (length < 0 || length > kMaxRequest) {
        reply(s, 413, QString());
        return;
    }
    if (buf.size() < headEnd + 4 + length)
        return;                                     // the form body is still coming
    const QByteArray body = buf.mid(headEnd + 4, length);
    const QByteArray method = request.at(0);
    QByteArray path = request.at(1);
    const int q = path.indexOf('?');
    if (q >= 0)
        path = path.left(q);
    buf.clear();
    handle(s, method, path, origin, body);
}

void PairServer::handle(QTcpSocket *s, const QByteArray &method, const QByteArray &path,
                        const QByteArray &origin, const QByteArray &body)
{
    // Each click on the page's sign-in link lands here: a SAML request is good for one use, so
    // the phone asks Slack for a new one every time and sends the browser on to it.
    if (path == "/sso" && method == "GET" && m_sso) {
        if (m_busy) {
            reply(s, 409, page(QLatin1String("The phone is busy with a sign-in. Check its screen, then try again.")));
            return;
        }
        m_ssoWaiting << QPointer<QTcpSocket>(s);
        emit ssoRequested();                        // one request, one address, per click
        return;
    }
    if (path != "/") {
        reply(s, 404, QString());
        return;
    }
    if (method == "GET") {
        reply(s, 200, page(QString()));
        return;
    }
    if (method != "POST") {
        reply(s, 405, QString());
        return;
    }
    // Only this page's own form may post: a web site open in a browser on the same network
    // must not be able to push a session of its choosing into the phone.
    if (!origin.isEmpty() && origin != address().toLatin1()) {
        reply(s, 403, QString());
        return;
    }
    if (m_busy) {
        reply(s, 409, page(QLatin1String("The phone already has a sign-in waiting. Check its screen, then send again.")));
        return;
    }
    const QString kind = formValue(body, "kind");
    if (kind == QLatin1String("token")) {
        const QString token = formValue(body, "token");
        const QString d = formValue(body, "d");
        if (token.isEmpty() || d.isEmpty() || token.length() > kMaxToken || d.length() > kMaxCookie) {
            reply(s, 400, page(QLatin1String("Both the token and the d cookie are needed.")));
            return;
        }
        reply(s, 200, QString());                   // the done page: the phone says how it went
        m_busy = true;
        emit received(QLatin1String("token"), token, d);
    } else if (kind == QLatin1String("sso")) {
        const QString redirect = formValue(body, "redirect");
        if (redirect.isEmpty() || redirect.length() > kMaxRedirect) {
            reply(s, 400, page(QLatin1String("Paste the address the browser ended on.")));
            return;
        }
        reply(s, 200, QString());
        m_busy = true;
        emit received(QLatin1String("sso"), redirect, QString());
    } else {
        reply(s, 400, page(QLatin1String("Choose a way in.")));
    }
}

// A fresh address for one browser waiting on /sso; "" when Slack didn't give one.
void PairServer::ssoUrl(const QString &url)
{
    bool ok = url.startsWith(QLatin1String("https://"));
    for (int i = 0; ok && i < url.length(); ++i) {     // it goes into a header: no spaces, no CR/LF
        const ushort c = url.at(i).unicode();
        ok = c > 0x20 && c < 0x7f;
    }
    QTcpSocket *s = 0;
    while (!s && !m_ssoWaiting.isEmpty()) {            // the oldest browser still connected
        QTcpSocket *next = m_ssoWaiting.takeFirst();
        if (next && m_buf.contains(next))
            s = next;
    }
    if (!s)
        return;
    if (!ok) {
        reply(s, 502, page(QLatin1String("The phone couldn't get a sign-in link from Slack. Try again.")));
        return;
    }
    // Bytes as Slack sent them: re-encoding would break the request's signature.
    s->write("HTTP/1.1 302 Found\r\nLocation: " + url.toLatin1()
             + "\r\nContent-Length: 0\r\nCache-Control: no-store\r\n"
               "Referrer-Policy: no-referrer\r\nConnection: close\r\n\r\n");
    s->disconnectFromHost();
}

void PairServer::reply(QTcpSocket *s, int status, const QString &html)
{
    const char *text = status == 200 ? "OK" : status == 400 ? "Bad Request" : status == 404 ? "Not Found"
                     : status == 403 ? "Forbidden" : status == 502 ? "Bad Gateway"
                     : status == 405 ? "Method Not Allowed" : status == 409 ? "Conflict"
                     : "Payload Too Large";
    QString content = html;
    if (content.isEmpty()) {
        content = status == 200
            ? QLatin1String("<!DOCTYPE html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
                            "content=\"width=device-width,initial-scale=1\"><title>Sent</title>"
                            "<style>body{font:16px sans-serif;background:#1a1d21;color:#d1d2d3;max-width:36em;"
                            "margin:2em auto;padding:0 1em}</style></head><body><h1>Sent to the phone</h1>"
                            "<p><b>Now tap &quot;Yes, sign in&quot; on the phone.</b> If it says Slack refused the "
                            "session, go back to this address and send it again.</p></body></html>")
            : QLatin1String("<!DOCTYPE html><p>Not available.</p>");
    }
    const QByteArray bytes = content.toUtf8();
    QByteArray out = "HTTP/1.1 " + QByteArray::number(status) + " " + text + "\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        "Content-Length: " + QByteArray::number(bytes.size()) + "\r\n"
        "Cache-Control: no-store\r\n"
        "Referrer-Policy: same-origin\r\n"
        "X-Frame-Options: DENY\r\n"
        "Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; form-action 'self'\r\n"
        "Connection: close\r\n\r\n";
    out += bytes;
    s->write(out);
    s->disconnectFromHost();
}

QString PairServer::page(const QString &error) const
{
    QString sso;
    if (m_sso) {
        sso = QLatin1String("<h2>Single sign-on</h2><ol>"
                            "<li><a href=\"/sso\" target=\"_blank\" rel=\"noopener noreferrer\">Open your workspace's "
                            "sign-in</a>. Each click is a new link. In the new tab press F12 and open <b>Console</b> "
                            "before you sign in.</li>"
                            "<li>Sign in. The last page tries to open an address starting with <code>ul-slack://</code>. "
                            "Copy it: right-click its &quot;open Slack&quot; link and copy the link address, or take it from "
                            "the Console line that says it failed to launch.</li>"
                            "<li>Paste it here:</li></ol>"
                            "<form method=\"post\" action=\"/\"><input type=\"hidden\" name=\"kind\" value=\"sso\">"
                            "<textarea name=\"redirect\" rows=\"3\" autocomplete=\"off\" spellcheck=\"false\">"
                            "</textarea><button>Finish sign-in</button></form><h2>Or: your browser's session</h2>");
    } else {
        sso = QLatin1String("<h2>Your browser's session</h2>");
    }
    return QLatin1String("<!DOCTYPE html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
                         "content=\"width=device-width,initial-scale=1\"><meta name=\"referrer\" content=\"same-origin\">"
                         "<title>Symbslack sign-in</title><style>"
                         "body{font:16px system-ui,sans-serif;background:#1a1d21;color:#d1d2d3;max-width:36em;"
                         "margin:2em auto;padding:0 1em}"
                         "input,textarea{width:100%;box-sizing:border-box;font:inherit;padding:.5em;margin:.3em 0 1em;"
                         "background:#232529;color:#fff;border:1px solid #323538}"
                         "button{font:inherit;padding:.6em 1.2em;background:#007a5a;color:#fff;border:0}"
                         "a{color:#1d9bd1}.note{color:#9a9c9e;font-size:.9em}li{margin:.5em 0}pre{background:#232529;padding:.6em;white-space:pre-wrap;word-break:break-all}.err{color:#e01e5a}"
                         "</style></head><body><h1>Sign the phone in to ")
        + escapeHtml(m_team.isEmpty() ? QLatin1String("Slack") : m_team)
        + QLatin1String("</h1><p class=\"err\">") + escapeHtml(error) + QLatin1String("</p>") + sso
        + QLatin1String("<ol>"
                        "<li>On this computer open <a href=\"https://app.slack.com/\" target=\"_blank\" "
                        "rel=\"noopener noreferrer\">app.slack.com</a> and sign in to your workspace in the browser "
                        "(not the Slack app).</li>"
                        "<li>Open the developer tools: F12 (Mac: Cmd+Option+I).</li>"
                        "<li><b>Token:</b> in the Console tab paste this and press Enter (if the browser refuses the "
                        "paste, type <code>allow pasting</code> first):"
                        "<pre>Object.values(JSON.parse(localStorage.localConfig_v2).teams).map(t =&gt; t.name + &quot;: &quot; + t.token)</pre>"
                        "Copy the <code>xoxc-</code> value of your workspace.</li>"
                        "<li><b>d cookie:</b> Application tab (Firefox: Storage), Cookies, https://app.slack.com, "
                        "the cookie named <code>d</code>: copy its whole value (<code>xoxd-</code>...).</li>"
                        "<li>Paste both below. Don't sign out in that browser afterwards: it is the same session.</li></ol>"
                        "<p class=\"note\">These two give full access to your account. Don't send them to anyone.</p>"
                        "<form method=\"post\" action=\"/\"><input type=\"hidden\" name=\"kind\" value=\"token\">"
                        "<label>Token (starts with xoxc-)<input name=\"token\" autocomplete=\"off\" "
                        "spellcheck=\"false\"></label>"
                        "<label>d cookie (starts with xoxd-)<input name=\"d\" autocomplete=\"off\" "
                        "spellcheck=\"false\"></label><button>Send to the phone</button></form>"
                        "<p class=\"note\">This page is not encrypted: use it on your home Wi-Fi, not a public "
                        "network. It closes ten minutes after the phone opened it. The session is kept "
                        "only on the phone.</p>"
                        "</body></html>");
}
