#ifndef STORAGE_H
#define STORAGE_H

#include <QObject>
#include <QString>

// Settings > Storage (W8): how much the app keeps on the phone, and a way to drop it.
// Only the app's own caches; photos, videos and files the user saved stay where they are.
class Storage : public QObject
{
    Q_OBJECT
public:
    explicit Storage(QObject *parent = 0);

    Q_INVOKABLE double voiceBytes() const;     // played voice notes (AudioCache's folder)
    Q_INVOKABLE double pictureBytes() const;   // avatars, thumbnails, stickers (the QML disk cache)
    Q_INVOKABLE void clearPictures();          // next view fetches them again

    static QString cacheRoot();                // where RelayNam keeps its disk caches
    static double folderBytes(const QString &dir);
};

#endif
