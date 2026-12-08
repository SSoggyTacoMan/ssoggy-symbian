// Photos for sending: find the phone's pictures, and shrink one into a small JPEG.
//
// Both run on worker threads: a 12 MP N8 photo takes about a second to decode even at
// 1/8 scale, and a full scan of E:\Images touches thousands of files. The UI thread
// never blocks on either.

#ifndef SYMBSLACK_PHOTOS_H
#define SYMBSLACK_PHOTOS_H

#include <QtCore/QByteArray>
#include <QtCore/QString>
#include <QtCore/QStringList>
#include <QtCore/QThread>

// Newest pictures first, at most `max`, from the usual picture folders.
class GalleryThread : public QThread
{
    Q_OBJECT
public:
    // why: no nullptr before C++11
    explicit GalleryThread(int limit, QObject *parent = 0) : QThread(parent), limit(limit) {}  // NOSONAR
    int limit;
    QStringList found;
protected:
    void run();
};

// `path` -> `jpeg`: at most PHOTO_MAX_SIDE px on the long side and PHOTO_MAX_BYTES,
// re-encoded from pixels (so no EXIF, location included, ever leaves the phone).
// On failure `jpeg` stays empty and `error` says why, for the user.
class PhotoPrepThread : public QThread
{
    Q_OBJECT
public:
    explicit PhotoPrepThread(const QString &path, QObject *parent = 0) : QThread(parent), path(path) {}  // NOSONAR
    QString path;
    QByteArray jpeg;
    QString error;
protected:
    // why: no 'override' before C++11
    void run();  // NOSONAR
};

enum { PHOTO_MAX_SIDE = 1280, PHOTO_MAX_BYTES = 900 * 1024 };  // NOSONAR

// Shrinks/re-encodes one image file. Used by PhotoPrepThread and the desktop tests.
QByteArray preparePhoto(const QString &path, QString *error);

// The usual picture folders on this platform.
QStringList pictureRoots();

#endif
