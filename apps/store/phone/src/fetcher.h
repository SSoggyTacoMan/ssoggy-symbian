#ifndef SYMSTORE_FETCHER_H
#define SYMSTORE_FETCHER_H

#include <QtCore/QMap>
#include <QtCore/QObject>
#include <QtCore/QString>
#include <QtCore/QTime>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QSslError>

#include "sha256.h"

class Config;
class QFile;

// All of the manager's network traffic, so the rest of the app never handles a URL.
//
// QML names a file ("catalog.json", "Symchat.sis"), never an address. The fetcher maps it onto
// the configured backend, so a catalog (remote data) can't steer a download somewhere else:
//
//   direct  https://github.com/<repo>/releases/latest/download/<file>
//           follows GitHub's redirect, but only to github.com or *.githubusercontent.com over https
//           (needs a firmware with TLS 1.2 and current root certificates: Reborn CFW)
//   relay   https://<host>:<port>/store/<file>
//           a self-signed certificate pinned on first use (trust on first use) and an optional key
//
// fetchText("catalog.json") also fetches catalog.json.sig from the same place and checks it
// (Ed25519, ed25519.h) against STORE_CATALOG_PUBLIC_KEY in version.h before textDone hands the
// text to QML. So the relay, or anything else on the way, can't serve a catalog of its own with
// matching sha256 values: a missing, malformed or wrong signature fails the fetch (one exception
// during the 1.1.0 rollout: STORE_ACCEPT_UNSIGNED_CATALOG in version.h).
//
// A download streams into <name>.part while its SHA-256 is computed, is checked against the
// size and sha256 the catalog states, and only then renamed to <name>.
class Fetcher : public QObject
{
    Q_OBJECT
public:
    explicit Fetcher(Config *config, QObject *parent = 0);
    ~Fetcher();

    // Small text file (catalog.json). Returns a job id; textDone follows, always asynchronously.
    Q_INVOKABLE int fetchText(const QString &file);
    // An app's .sis. `size` and `sha256` come from the catalog and are enforced.
    Q_INVOKABLE int download(const QString &file, int size, const QString &sha256);
    Q_INVOKABLE void cancel(int id);

    // The pinned relay certificate (SHA-256) as "AB:CD:...", "" if none yet.
    Q_INVOKABLE QString pinnedFingerprint() const;
    Q_INVOKABLE void resetPin();
    // "direct" or "relay", as configured; relay only when a relay host is set.
    Q_INVOKABLE QString mode() const;
    // How the last catalog that textDone delivered was checked: "signed", "unsigned" (taken without a
    // signature, rollout only) or "" (none yet).
    Q_INVOKABLE QString catalogSignature() const { return m_catalogSignature; }

signals:
    // status 200 with the text, or 0 with an error message in `text`.
    void textDone(int id, int status, const QString &text);
    void progress(int id, int received, int total);
    void downloadDone(int id, bool ok, const QString &path, const QString &error);

protected:
    void timerEvent(QTimerEvent *event);

private slots:
    void onReadyRead();
    void onFinished();
    void onSslErrors(QNetworkReply *reply, const QList<QSslError> &errors);

private:
    struct Job {
        Job() : id(0), isDownload(false), relay(false), sigPhase(false), expectedSize(0), reply(0), out(0), received(0), redirects(0) {}
        int id;
        bool isDownload;
        bool relay;             // the mode when the job started: a settings change mid-way can't widen the policy
        bool sigPhase;          // catalog.json arrived (in `catalog`); now fetching catalog.json.sig
        QString file;
        QByteArray catalog;
        int expectedSize;
        QString expectedSha;
        QNetworkReply *reply;
        QFile *out;
        Sha256 hash;
        QByteArray text;
        int received;
        int redirects;
        QTime activity;
    };

    int startJob(const QString &file, bool isDownload, int size, const QString &sha);
    void begin(Job *job, const QUrl &url);
    QUrl urlFor(const Job *job) const;
    bool allowed(const Job *job, const QUrl &url) const;
    Job *jobOf(QObject *reply) const;
    void fail(Job *job, const QString &message);
    void succeedDownload(Job *job);
    void startSignature(Job *job);
    void finishCatalog(Job *job, const QByteArray *sigFile);
    void release(Job *job, bool removePart);
    QString relayHost() const;
    int relayPort() const;
    QString pinKey() const;
    QString describe(Job *job, QNetworkReply *reply) const;

    Config *m_config;
    QNetworkAccessManager *m_nam;
    QMap<int, Job *> m_jobs;
    int m_nextId;
    int m_ticker;
    QString m_catalogSignature;
};

#endif
