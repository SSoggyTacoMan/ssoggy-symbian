#ifndef SYMSPOT_LOCALLIBRARY_H
#define SYMSPOT_LOCALLIBRARY_H

#include <QAbstractListModel>
#include <QHash>
#include <QList>
#include <QString>
#include <QStringList>
#include <QThread>
#include <QVariant>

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

// The phone's own music as a list model for QML: every song, sorted by
// artist, album and track number, optionally filtered by a search text.
//
// Rows look like the relay's song entries (kind, uri, name, artists, album,
// ms, img), so the same list rows and Now Playing can show them; `kind` is
// "local" and `uri` and `img` are file:/// URLs.
class LocalLibrary : public QAbstractListModel
{
    Q_OBJECT
    Q_PROPERTY(int count READ count NOTIFY countChanged)
    Q_PROPERTY(int total READ total NOTIFY countChanged)
    Q_PROPERTY(bool scanning READ scanning NOTIFY scanningChanged)
    Q_PROPERTY(int found READ found NOTIFY foundChanged)
    Q_PROPERTY(bool scanned READ scanned NOTIFY scanningChanged)
    Q_PROPERTY(QString filter READ filter WRITE setFilter NOTIFY filterChanged)

public:
    enum Roles {
        KindRole = Qt::UserRole + 1,
        UriRole,
        NameRole,
        ArtistsRole,
        AlbumRole,
        NumberRole,
        MsRole,
        ImgRole,
        SectionRole
    };

    // `cacheFile` keeps the last scan, so the list shows at once next time.
    LocalLibrary(const QString &cacheFile, const QString &artDir, QObject *parent = 0);
    ~LocalLibrary();

    int rowCount(const QModelIndex &parent = QModelIndex()) const;
    QVariant data(const QModelIndex &index, int role) const;
#if QT_VERSION >= 0x050000
    QHash<int, QByteArray> roleNames() const;
#endif

    int count() const { return m_view.size(); }
    int total() const { return m_all.size(); }
    bool scanning() const { return m_scanner != 0; }
    bool scanned() const { return m_scanned; }
    int found() const { return m_found; }
    QString filter() const { return m_filter; }
    void setFilter(const QString &text);

    // Look for music again (in the background). Does nothing if a scan runs.
    Q_INVOKABLE void scan();
    // The row as a plain object, like a relay song entry.
    Q_INVOKABLE QVariantMap get(int row) const;
    // Every row shown now (after the filter), for a play queue.
    Q_INVOKABLE QVariantList entries() const;

signals:
    void countChanged();
    void scanningChanged();
    void foundChanged();
    void filterChanged();
    void scanFinished(int total);

private slots:
    void onProgress(int found);
    void onScanFinished();

private:
    QVariantMap entry(const LocalTrack &t) const;
    void rebuildView();
    void filterView();
    void load();
    void save() const;

    QString m_cacheFile;
    QString m_artDir;
    QList<LocalTrack> m_all;
    QList<int> m_view;       // indexes into m_all that match the filter
    QString m_filter;
    LibraryScanner *m_scanner;
    int m_found;
    bool m_scanned;          // a scan finished during this run
};

#endif
