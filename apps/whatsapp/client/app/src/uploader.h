#ifndef UPLOADER_H
#define UPLOADER_H

#include <QHash>
#include <QMap>
#include <QObject>
#include <QStringList>
#include <QVariantList>

class Config;
class QDirIterator;
class QNetworkAccessManager;
class QNetworkReply;

// Sends voice notes and photos to the relay as raw bytes (the relay converts, shrinks and strips
// them), and finds the phone's recent photos for the picker without blocking the UI.
class Uploader : public QObject
{
    Q_OBJECT
public:
    explicit Uploader(Config *config, QObject *parent = 0);
    ~Uploader();

    // kind: "voice" or "photo". Returns "" when started, else the reason it could not be.
    // number: the tag of the WhatsApp number it was written under ("" = unknown), see Outbox.qml.
    Q_INVOKABLE QString send(const QString &kind, const QString &path, const QString &chatId,
                             const QString &clientId, const QString &caption, const QString &number);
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
    void scanSome();

private:
    Config *m_config;
    QNetworkAccessManager *m_nam;
    QHash<QNetworkReply *, QString> m_pending;
    // Photo scan: Qt for Symbian has no QtConcurrent, so the folders are walked a few dozen files
    // per event-loop turn on the main thread; the UI keeps drawing in between.
    QStringList m_roots;
    QDirIterator *m_it;
    QMap<qint64, QString> m_found;
    int m_max;
    bool m_scanning;
};

#endif
