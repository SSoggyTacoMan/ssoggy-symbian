#ifndef DOWNLOADS_H
#define DOWNLOADS_H

#include <QObject>
#include <QHash>
#include <QString>

class Config;
class QFile;
class QNetworkAccessManager;
class QNetworkReply;

// Videos and documents (W5). The phone's own player and viewers open them, and they cannot send our
// signed headers or read the app's private folder, so the relay's file is saved to a public folder
// first: E:\Videos\Symchat for videos, E:\Downloads\Symchat for documents (C:\Data\... without a card).
// Written in chunks as it arrives: a 25 MB document never sits in RAM.
class Downloads : public QObject
{
    Q_OBJECT
public:
    explicit Downloads(Config *config, QObject *parent = 0);

    // kind: "video" (relay /media/{id}/video, saved as <hash>.mp4), "file" (/media/{id}/file, saved as NAME)
    // or "image" (W7 "Save to phone": /media/{id}?w=1280, EXIF already gone, saved as Symchat-<hash>.jpg
    // in E:\Images\Symchat, where the Gallery finds it).
    Q_INVOKABLE void fetch(const QString &messageId, const QString &kind, const QString &name);
    Q_INVOKABLE QString saved(const QString &messageId) const;   // file URL of an earlier download, or ""
    Q_INVOKABLE bool busy(const QString &messageId) const;
    Q_INVOKABLE void cancel(const QString &messageId);
    Q_INVOKABLE bool open(const QString &url);                   // hand a file URL to the phone's own app
    Q_INVOKABLE bool canOpen(const QString &url) const;          // a viewable type this class saved itself
    Q_INVOKABLE QString folder(const QString &kind) const;       // where that kind is saved, for Settings

    // A name the phone's file system takes (no path, no reserved characters, at most 80 chars).
    static QString safeName(const QString &name);
    // Whether NAME's extension is on the viewable allow-list (filepolicy.cpp). Other files are saved
    // as NAME.download and never opened from the app.
    static bool openableName(const QString &name);
    // Whether the file's first 4 KB match the type its extension claims (filepolicy.cpp).
    static bool contentOk(const QString &path);

signals:
    void ready(const QString &messageId, const QString &url);
    void progress(const QString &messageId, double fraction);
    void failed(const QString &messageId, const QString &reason);

private slots:
    void readyRead();
    void finished();
    void onProgress(qint64 done, qint64 total);

private:
    struct Job { QString id; QString path; QFile *file; };
    QString uniquePath(const QString &dir, const QString &name) const;
    void remember(const QString &messageId, const QString &path);
    bool isRemembered(const QString &path) const;

    Config *m_config;
    QNetworkAccessManager *m_nam;
    QHash<QNetworkReply *, Job> m_jobs;
};

#endif
