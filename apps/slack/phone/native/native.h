// `native`: the C++ helpers QML can't do itself. Exposed as a context property.
//
//  - Which host the relay's trust-on-first-use certificate pin applies to (only that one).
//  - Photos: list the phone's pictures, and upload one shrunk to a small JPEG as
//    multipart/form-data (XHR can't send binary) to the relay's /upload.
//  - Secure random bytes from the OS (multipart boundaries).
//  - Background life (from Symchat): a Belle discreet popup for alerts while the app is
//    hidden, sending the app to the background instead of quitting, and opening message
//    links in the phone's own browser / mail / dialler (http, https, mailto, tel only).
//
//  - Direct mode pairing: a one-time page on the phone's Wi-Fi address, so the token is typed on a
//    computer (pair.h).
//
//  - Direct mode: the Slack session (xoxc- token + d cookie) for the network manager, which
//    adds Authorization, Cookie and User-Agent to https requests to slack.com only (QML's
//    XMLHttpRequest may not set Cookie or User-Agent), and the d cookie Slack sets at sign-in.

#ifndef SYMBSLACK_NATIVE_H
#define SYMBSLACK_NATIVE_H

#include <QtCore/QByteArray>
#include <QtCore/QHash>
#include <QtCore/QList>
#include <QtCore/QPair>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QString>
#include <QtCore/QStringList>
#include <QtCore/QVariant>

class QNetworkAccessManager;
class QNetworkReply;
class QUrl;
class GalleryThread;
class PhotoPrepThread;
class PairServer;

class Native : public QObject
{
    Q_OBJECT
public:
    explicit Native(QObject *parent = 0);
    ~Native();

    // ---- used from C++ (the network manager) ----
    static bool secureRandomBytes(int n, QByteArray *out);  // false: no entropy, never guesses
    static bool isRelayHost(const QString &host, int port);
    // Direct mode. slack.com and *.slack.com over https: the API and private files.
    static bool isSlackHost(const QUrl &url);
    // https and an allowed image host (the relay's media.allowed_url): avatars, emoji, files.
    static bool isSlackImageUrl(const QUrl &url);
    // The headers the network manager adds to a Slack request; empty when signed out.
    static QList<QPair<QByteArray, QByteArray> > slackHeaders();
    static QByteArray userAgent();
    // A Slack response's Set-Cookie: remembers a new `d` (the sign-in answer carries it).
    static void noteSlackCookies(QNetworkReply *reply);
    void setNetworkAccessManager(QNetworkAccessManager *nam) { m_nam = nam; }

    // ---- QML ----
    // The relay's https URL; its certificate may be pinned on first use. "" = none.
    Q_INVOKABLE void setRelayUrl(const QString &url);

    // Newest pictures first (paths), at most `max`; answered by galleryReady.
    Q_INVOKABLE void galleryScan(int max);
    // POST `fields` + the picture at `path` (shrunk, re-encoded, as `fileField`
    // "photo.jpg") as multipart/form-data, only to the relay's https /upload. Returns an id
    // for httpDone / uploadProgress / httpAbort; 0 = refused. A picture that can't be read
    // ends with httpDone status 0 and a {"error":"bad_photo","detail":...} body.
    Q_INVOKABLE int uploadPhoto(const QString &url, const QVariantMap &headers, const QVariantMap &fields,
                                const QString &fileField, const QString &path);
    Q_INVOKABLE void httpAbort(int id);

    // Direct mode: the session the network manager sends to Slack ("" "" = signed out).
    Q_INVOKABLE void setSlackSession(const QString &token, const QString &d);
    // The `d` cookie the last sign-in response set, and forgetting it.
    Q_INVOKABLE QString signInCookie() const;
    Q_INVOKABLE void clearSignInCookie();
    // n secure random bytes as hex, "" when the OS has no entropy yet (never guessed).
    Q_INVOKABLE QString randomHex(int n) const;

    // Direct mode sign-in from a computer: serves a one-time page on the phone's Wi-Fi address
    // (pair.h) and returns its address, "" when there is no private Wi-Fi address. The result
    // arrives as pairReceived; pairStop() closes the page (also on its own: pairEnded).
    Q_INVOKABLE QString pairStart(const QString &team, bool sso);
    // The answer to pairSsoRequested: a fresh sign-in address, "" when Slack gave none.
    Q_INVOKABLE void pairSsoUrl(const QString &url);
    Q_INVOKABLE void pairStop();
    // The sign-in page is busy with a request: the pairing page refuses a submission meanwhile.
    Q_INVOKABLE void pairSetBusy(bool busy);

    // A discreet popup ("Aino in #general" / the message); tapping it brings the app back.
    Q_INVOKABLE void notify(const QString &title, const QString &text);
    // Hide the app; it keeps its long-poll open so alerts still arrive. Exit is in the menu.
    Q_INVOKABLE void minimize();
    // http(s) -> Web browser, mailto -> mail editor, tel -> the phone's "Call?" prompt.
    // Anything else (file:, javascript:, app schemes) is refused: returns false.
    Q_INVOKABLE bool openUrl(const QString &url);
    // False when this Qt build has no TLS: direct mode cannot work without it.
    Q_INVOKABLE bool sslSupported() const;

signals:
    void httpDone(int id, int status, const QString &body, const QString &retryAfter);
    void galleryReady(const QStringList &paths);
    void uploadProgress(int id, int sent, int total);
    // From the pairing page: kind "token" (a = xoxc- token, b = d cookie) or "sso" (a = address).
    void pairReceived(const QString &kind, const QString &a, const QString &b);
    void pairEnded(const QString &reason);
    void pairSsoRequested();                   // the page's sign-in link was clicked

private slots:
    void httpFinished();
    void galleryDone();
    void photoPrepared();
    void uploadProgressed(qint64 sent, qint64 total);

private:
    QNetworkAccessManager *m_nam;
    int m_nextHttp;
    QHash<int, QPointer<QNetworkReply> > m_http;

    struct Upload {
        Upload() : thread(0), aborted(false) {}  // NOSONAR
        QString url;
        QVariantMap headers;
        QVariantMap fields;
        QString fileField;
        PhotoPrepThread *thread;
        bool aborted;                   // cancelled; the thread is still running
    };
    QHash<int, Upload> m_uploads;       // photos being prepared (not yet sent)
    GalleryThread *m_gallery;
    PairServer *m_pair;
    int nextId();
    static bool uploadAllowed(const QUrl &u);
};

#endif
