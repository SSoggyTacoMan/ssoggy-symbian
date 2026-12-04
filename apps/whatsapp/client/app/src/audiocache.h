#ifndef AUDIOCACHE_H
#define AUDIOCACHE_H

#include <QObject>
#include <QHash>
#include <QString>

class Config;
class QNetworkAccessManager;
class QNetworkReply;

// Voice notes: the phone's media player can't send our key header, so the relay's .m4a is
// downloaded to the app's private folder first and played from there.
class AudioCache : public QObject
{
    Q_OBJECT
public:
    explicit AudioCache(Config *config, QObject *parent = 0);

    Q_INVOKABLE QString cached(const QString &messageId) const;  // file URL or ""
    Q_INVOKABLE void fetch(const QString &messageId);
    Q_INVOKABLE bool busy(const QString &messageId) const;
    Q_INVOKABLE void clear();

signals:
    void ready(const QString &messageId, const QString &url);
    void failed(const QString &messageId, const QString &reason);

private slots:
    void finished();

private:
    QString pathFor(const QString &messageId) const;
    void prune();

    Config *m_config;
    QNetworkAccessManager *m_nam;
    QString m_dir;
    QHash<QNetworkReply *, QString> m_pending;
};

#endif
