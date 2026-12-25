#ifndef ATTACHMENTSAVER_H
#define ATTACHMENTSAVER_H

#include <QHash>
#include <QObject>
#include <QNetworkAccessManager>
#include <QString>

class QFile;
class QNetworkReply;

// Downloads one message attachment with the paired device's bearer token and saves it
// under E:/Symmagister (Symbian) or ~/Symmagister (desktop dev). The token is never put
// in the URL. QML gets `saved(path)` or `failed(message)` signals.
class AttachmentSaver : public QObject
{
    Q_OBJECT
public:
    explicit AttachmentSaver(QObject *parent = 0);

public slots:
    void save(const QString &url, const QString &token, const QString &fileName);

signals:
    void saved(const QString &path);
    void failed(const QString &message);

private slots:
    void readyRead();
    void finished();

private:
    struct Download {
        QString name;
        QFile *file;        // the .part file, once the first bytes of a 200 arrived
        bool broken;        // writing it failed
    };
    bool store(QNetworkReply *reply, Download &download);

    QNetworkAccessManager m_manager;
    QHash<QNetworkReply *, Download> m_downloads;
};

#endif
