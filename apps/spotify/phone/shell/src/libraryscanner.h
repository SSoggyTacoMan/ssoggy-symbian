#ifndef SYMSPOT_LIBRARYSCANNER_H
#define SYMSPOT_LIBRARYSCANNER_H

#include <QHash>
#include <QList>
#include <QString>
#include <QStringList>
#include <QThread>

// One song file on the phone, with what its tags say.
struct LocalTrack
{
    QString path;    // "E:/Music/Artist/Song.mp3"
    QString title;   // from the tags, else the file name
    QString artist;  // "" when the tags don't say
    QString album;
    QString art;     // a cover image file for it, or ""
    int number;      // track number on the album, 0 if unknown
    int ms;          // length from the tags (TLEN), 0 if unknown
    qint64 size;     // file size and time, to skip re-reading unchanged files
    qint64 mtime;

    LocalTrack() : number(0), ms(0), size(0), mtime(0) {}
};

// Walks the phone's drives for music files in a background thread and
// reads their ID3 tags (and embedded or folder cover art).
class LibraryScanner : public QThread
{
    Q_OBJECT
public:
    LibraryScanner(const QStringList &roots, const QList<LocalTrack> &known,
                   const QString &artDir, QObject *parent = 0);

    void abort() { m_abort = true; }
    // Valid once finished() has been emitted.
    QList<LocalTrack> result() const { return m_result; }

signals:
    void progress(int found);

protected:
    void run();

private:
    void walk(const QString &dir, int depth);
    void addFile(const QString &path, const QString &folderArt);

    QStringList m_roots;
    QHash<QString, LocalTrack> m_known;
    QString m_artDir;
    QHash<QString, QString> m_albumArt;  // folder+album -> saved cover
    QList<LocalTrack> m_result;
    volatile bool m_abort;
};

#endif
