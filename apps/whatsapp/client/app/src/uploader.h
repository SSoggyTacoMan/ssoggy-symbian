#ifndef UPLOADER_H
#define UPLOADER_H

#include <QFutureWatcher>
#include <QHash>
#include <QObject>
#include <QStringList>
#include <QVariantList>

class Config;
class QNetworkAccessManager;
class QNetworkReply;

// Sends voice notes and photos to the relay as raw bytes (the relay converts, shrinks and strips
// them), and finds the phone's recent photos for the picker without blocking the UI.
class Uploader : public QObject
{
    Q_OBJECT
public:
    explicit Uploader(Config *config, QObject *parent = 0);

    // kind: "voice" or "photo". Returns "" when started, else the reason it could not be.
    Q_INVOKABLE QString send(const QString &kind, const QString &path, const QString &chatId,
                             const QString &clientId, const QString &caption);
    Q_INVOKABLE void abort(const QString &clientId);
    Q_INVOKABLE bool busy(const QString &clientId) const;
    Q_INVOKABLE void recentPhotos(int max);

signals:
    void progress(const QString &clientId, qint64 sent, qint64 total);
    // status: HTTP status (202/200 ok), 0 = network error; body = relay's JSON reply
    void finished(const QString &clientId, int status, const QString &body);
    void photosReady(const QVariantList &photos);

private slots:
    void onProgress(qint64 sent, qint64 total);
    void onFinished();
    void onScanned();

private:
    Config *m_config;
    QNetworkAccessManager *m_nam;
    QHash<QNetworkReply *, QString> m_pending;
    QFutureWatcher<QStringList> m_scan;
};

#endif
