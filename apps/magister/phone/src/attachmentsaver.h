#ifndef ATTACHMENTSAVER_H
#define ATTACHMENTSAVER_H

#include <QHash>
#include <QObject>
#include <QNetworkAccessManager>
#include <QString>

class QFile;
class QNetworkReply;
class QTimer;

// Downloads one message attachment with the paired device's bearer token and saves it
// under E:/Symmagister (Symbian) or ~/Symmagister (desktop dev). The token is never put
// in the URL. QML gets `saved(path, picture)` or `failed(message)` signals.
class AttachmentSaver : public QObject
{
    Q_OBJECT
public:
    // `manager` decides which certificates are good (relaytrust.h). It stays the caller's.
    explicit AttachmentSaver(QNetworkAccessManager *manager, QObject *parent = 0);

    // Give up after this long without a byte; Qt 4 has no request timeout of its own.
    void setIdleTimeout(int ms) { m_idleMs = ms; }

public slots:
    void save(const QString &url, const QString &token, const QString &fileName);

signals:
    // picture: an image this app can show itself; anything else is for another app to open.
    void saved(const QString &path, bool picture);
    void failed(const QString &message);

private slots:
    void idle();
    void readyRead();
    void finished();

private:
    struct Download {
        QString name;
        QFile *file;        // the .part file, once the first bytes of a 200 arrived
        QTimer *idle;       // aborts a reply that stopped arriving
        bool broken;        // writing it failed
    };
    bool store(QNetworkReply *reply, Download &download);

    int m_idleMs;
    QNetworkAccessManager *m_manager;
    QHash<QNetworkReply *, Download> m_downloads;
};

#endif
