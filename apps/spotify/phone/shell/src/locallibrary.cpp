#include "locallibrary.h"

#include <QDataStream>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QUrl>

// The list model; finding the files is libraryscanner.cpp, reading their tags id3tags.cpp.

static const quint32 kCacheMagic = 0x53594c31;  // "SYL1"

LocalLibrary::LocalLibrary(const QString &cacheFile, const QString &artDir, QObject *parent)
    : QAbstractListModel(parent), m_cacheFile(cacheFile), m_artDir(artDir), m_scanner(0),
      m_found(0), m_scanned(false)
{
#if QT_VERSION < 0x050000
    QHash<int, QByteArray> roles;
    roles[KindRole] = "kind";
    roles[UriRole] = "uri";
    roles[NameRole] = "name";
    roles[ArtistsRole] = "artists";
    roles[AlbumRole] = "album";
    roles[NumberRole] = "number";
    roles[MsRole] = "ms";
    roles[ImgRole] = "img";
    roles[SectionRole] = "section";
    setRoleNames(roles);
#endif
    load();
    rebuildView();
}

LocalLibrary::~LocalLibrary()
{
    if (m_scanner) {
        m_scanner->abort();
        m_scanner->wait();
    }
}

#if QT_VERSION >= 0x050000
QHash<int, QByteArray> LocalLibrary::roleNames() const
{
    QHash<int, QByteArray> roles;
    roles[KindRole] = "kind";
    roles[UriRole] = "uri";
    roles[NameRole] = "name";
    roles[ArtistsRole] = "artists";
    roles[AlbumRole] = "album";
    roles[NumberRole] = "number";
    roles[MsRole] = "ms";
    roles[ImgRole] = "img";
    roles[SectionRole] = "section";
    return roles;
}
#endif

static QString fileUrl(const QString &path)
{
    return path.isEmpty() ? QString() : QString::fromLatin1(QUrl::fromLocalFile(path).toEncoded());
}

int LocalLibrary::rowCount(const QModelIndex &parent) const
{
    return parent.isValid() ? 0 : m_view.size();
}

QVariant LocalLibrary::data(const QModelIndex &index, int role) const
{
    if (!index.isValid() || index.row() >= m_view.size())
        return QVariant();
    const LocalTrack &t = m_all.at(m_view.at(index.row()));
    switch (role) {
    case KindRole: return QString::fromLatin1("local");
    case UriRole: return fileUrl(t.path);
    case Qt::DisplayRole:
    case NameRole: return t.title;
    case ArtistsRole: return t.artist.isEmpty() ? QString::fromLatin1("Unknown artist") : t.artist;
    case AlbumRole: return t.album;
    case NumberRole: return t.number;
    case MsRole: return t.ms;
    case ImgRole: return fileUrl(t.art);
    case SectionRole: return t.artist.isEmpty() ? QString::fromLatin1("Unknown artist") : t.artist;
    }
    return QVariant();
}

QVariantMap LocalLibrary::entry(const LocalTrack &t) const
{
    QVariantMap m;
    m.insert(QLatin1String("kind"), QString::fromLatin1("local"));
    m.insert(QLatin1String("uri"), fileUrl(t.path));
    m.insert(QLatin1String("name"), t.title);
    m.insert(QLatin1String("artists"), t.artist.isEmpty() ? QString::fromLatin1("Unknown artist") : t.artist);
    m.insert(QLatin1String("album"), t.album);
    m.insert(QLatin1String("number"), t.number);
    m.insert(QLatin1String("ms"), t.ms);
    m.insert(QLatin1String("img"), fileUrl(t.art));
    m.insert(QLatin1String("artist_id"), QString());
    m.insert(QLatin1String("album_id"), QString());
    return m;
}

QVariantMap LocalLibrary::get(int row) const
{
    if (row < 0 || row >= m_view.size())
        return QVariantMap();
    return entry(m_all.at(m_view.at(row)));
}

QVariantList LocalLibrary::entries() const
{
    QVariantList list;
    foreach (int i, m_view)
        list.append(entry(m_all.at(i)));
    return list;
}

void LocalLibrary::setFilter(const QString &text)
{
    QString f = text.trimmed();
    if (f == m_filter)
        return;
    m_filter = f;
    emit filterChanged();
    rebuildView();
}

void LocalLibrary::rebuildView()
{
    beginResetModel();
    filterView();
    endResetModel();
    emit countChanged();
}

// Fill m_view from m_all; call between beginResetModel() and endResetModel().
void LocalLibrary::filterView()
{
    m_view.clear();
    for (int i = 0; i < m_all.size(); ++i) {
        const LocalTrack &t = m_all.at(i);
        if (m_filter.isEmpty() || t.title.contains(m_filter, Qt::CaseInsensitive)
                || t.artist.contains(m_filter, Qt::CaseInsensitive)
                || t.album.contains(m_filter, Qt::CaseInsensitive))
            m_view.append(i);
    }
}

void LocalLibrary::scan()
{
    if (m_scanner)
        return;
    QStringList roots;
#ifdef Q_OS_SYMBIAN
    // Mass memory, the memory card, and the phone memory's own Data folder.
    roots << QLatin1String("E:/") << QLatin1String("F:/") << QLatin1String("C:/Data/");
#else
    // On a computer (development): $SYMSPOT_MUSIC, else ~/Music.
    QString dev = QString::fromLocal8Bit(qgetenv("SYMSPOT_MUSIC"));
    roots << (dev.isEmpty() ? QDir::homePath() + QLatin1String("/Music") : dev);
#endif
    // Set before anything is emitted, so a handler that calls scan() again
    // sees a scan running.
    m_scanner = new LibraryScanner(roots, m_all, m_artDir, this);
    m_found = 0;
    emit foundChanged();
    connect(m_scanner, SIGNAL(progress(int)), this, SLOT(onProgress(int)));
    connect(m_scanner, SIGNAL(finished()), this, SLOT(onScanFinished()));
    // Symbian threads get a small stack unless asked; the walk recurses.
    m_scanner->setStackSize(64 * 1024);
    // Below the UI thread, so lists keep scrolling smoothly.
    m_scanner->start(QThread::LowPriority);
    if (!m_scanner->isRunning() && !m_scanner->isFinished()) {
        // The thread couldn't be made (out of memory): finished() will never
        // come. Keep the library as it is and let Refresh try again.
        LibraryScanner *scanner = m_scanner;
        m_scanner = 0;
        scanner->deleteLater();
        m_found = m_all.size();
        emit foundChanged();
        emit scanningChanged();
        return;
    }
    emit scanningChanged();
}

void LocalLibrary::onProgress(int found)
{
    m_found = found;
    emit foundChanged();
}

void LocalLibrary::onScanFinished()
{
    LibraryScanner *scanner = m_scanner;
    m_scanner = 0;
    // m_view indexes m_all: replace both inside one reset, so nothing reads
    // the old rows against the new list.
    beginResetModel();
    m_all = scanner->result();
    filterView();
    endResetModel();
    emit countChanged();
    scanner->deleteLater();
    m_found = m_all.size();
    m_scanned = true;
    save();
    emit foundChanged();
    emit scanningChanged();
    emit scanFinished(m_all.size());
}

void LocalLibrary::load()
{
    QFile file(m_cacheFile);
    if (!file.open(QIODevice::ReadOnly))
        return;
    QDataStream in(&file);
    in.setVersion(QDataStream::Qt_4_7);
    quint32 magic = 0;
    qint32 n = 0;
    in >> magic >> n;
    if (magic != kCacheMagic || n < 0 || n > 100000)
        return;
    QList<LocalTrack> all;
    for (qint32 i = 0; i < n && in.status() == QDataStream::Ok; ++i) {
        LocalTrack t;
        qint32 number = 0, ms = 0;
        in >> t.path >> t.title >> t.artist >> t.album >> t.art >> number >> ms >> t.size >> t.mtime;
        t.number = number;
        t.ms = ms;
        all.append(t);
    }
    if (in.status() == QDataStream::Ok)
        m_all = all;
}

void LocalLibrary::save() const
{
    QDir().mkpath(QFileInfo(m_cacheFile).absolutePath());
    QFile file(m_cacheFile);
    if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate))
        return;
    QDataStream out(&file);
    out.setVersion(QDataStream::Qt_4_7);
    out << kCacheMagic << qint32(m_all.size());
    foreach (const LocalTrack &t, m_all)
        out << t.path << t.title << t.artist << t.album << t.art << qint32(t.number) << qint32(t.ms)
            << t.size << t.mtime;
}
