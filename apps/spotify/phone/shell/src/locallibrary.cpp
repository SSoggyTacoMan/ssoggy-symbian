#include "locallibrary.h"

#include <QBuffer>
#include <QDataStream>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImage>
#include <QImageReader>
#include <QUrl>

#include <algorithm>

// File types the phone's own player (MMF) can play.
static bool isMusicFile(const QString &name)
{
    static const char *exts[] = {".mp3", ".m4a", ".aac", ".wma", ".wav"};
    for (unsigned i = 0; i < sizeof(exts) / sizeof(exts[0]); ++i) {
        if (name.endsWith(QLatin1String(exts[i]), Qt::CaseInsensitive))
            return true;
    }
    return false;
}

// Folders that never hold your music, and can be big: system areas, the
// camera's photos and videos, and Symspot's own cache.
static bool skipDir(const QString &name)
{
    if (name.startsWith(QLatin1Char('.')))
        return true;
    static const char *names[] = {"private", "sys", "resource", "system", "symspot",
                                  "images", "videos", "thumbnails", "cache"};
    for (unsigned i = 0; i < sizeof(names) / sizeof(names[0]); ++i) {
        if (name.compare(QLatin1String(names[i]), Qt::CaseInsensitive) == 0)
            return true;
    }
    return false;
}

// --- ID3 tags ------------------------------------------------------------------
//
// Just enough of ID3v1 and ID3v2.2/2.3/2.4 for title, artist, album, track
// number, length and the cover. Frames are read one at a time with seeks,
// so a big cover we don't need is never loaded.

namespace {

struct Tags
{
    QString title, artist, album, albumArtist;
    int number;
    int ms;
    QByteArray picture;
    int pictureType;  // 3 = front cover; -1 = none yet

    Tags() : number(0), ms(0), pictureType(-1) {}
};

const qint64 kMaxFrame = 4 * 1024 * 1024;

int be32(const uchar *p) { return (p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3]; }
int be24(const uchar *p) { return (p[0] << 16) | (p[1] << 8) | p[2]; }
int synchsafe(const uchar *p)
{
    return ((p[0] & 0x7f) << 21) | ((p[1] & 0x7f) << 14) | ((p[2] & 0x7f) << 7) | (p[3] & 0x7f);
}

// Undo ID3 "unsynchronisation": every FF 00 becomes FF.
QByteArray deunsync(const QByteArray &in)
{
    QByteArray out;
    out.reserve(in.size());
    for (int i = 0; i < in.size(); ++i) {
        out.append(in[i]);
        if (uchar(in[i]) == 0xff && i + 1 < in.size() && in[i + 1] == 0)
            ++i;
    }
    return out;
}

QString utf16(const char *p, int n, bool bigEndian)
{
    QString s;
    s.reserve(n / 2);
    for (int i = 0; i + 1 < n; i += 2) {
        ushort c = bigEndian ? ushort((uchar(p[i]) << 8) | uchar(p[i + 1]))
                             : ushort((uchar(p[i + 1]) << 8) | uchar(p[i]));
        if (c == 0)
            break;
        s.append(QChar(c));
    }
    return s;
}

// Text in one of ID3's four encodings, up to the first terminator (v2.4
// separates several values with one; we keep the first).
QString decodeText(char enc, const char *p, int n)
{
    switch (enc) {
    case 1:  // UTF-16 with a byte order mark
        if (n >= 2 && uchar(p[0]) == 0xfe && uchar(p[1]) == 0xff)
            return utf16(p + 2, n - 2, true);
        if (n >= 2 && uchar(p[0]) == 0xff && uchar(p[1]) == 0xfe)
            return utf16(p + 2, n - 2, false);
        return utf16(p, n, false);
    case 2:  // UTF-16BE
        return utf16(p, n, true);
    case 3: {  // UTF-8
        int len = 0;
        while (len < n && p[len])
            ++len;
        return QString::fromUtf8(p, len);
    }
    default: {  // ISO-8859-1
        int len = 0;
        while (len < n && p[len])
            ++len;
        return QString::fromLatin1(p, len);
    }
    }
}

QString frameText(const QByteArray &data)
{
    if (data.isEmpty())
        return QString();
    return decodeText(data[0], data.constData() + 1, data.size() - 1).trimmed();
}

// Where a terminated string in `enc` ends (index after its terminator).
int skipString(const QByteArray &d, int pos, char enc)
{
    if (enc == 1 || enc == 2) {
        while (pos + 1 < d.size() && (d[pos] || d[pos + 1]))
            pos += 2;
        return pos + 2;
    }
    while (pos < d.size() && d[pos])
        ++pos;
    return pos + 1;
}

// APIC (v2.3/2.4): enc, MIME type\0, picture type, description\0, data.
// PIC (v2.2):      enc, 3-letter format, picture type, description\0, data.
void takePicture(const QByteArray &d, bool v22, Tags &tags)
{
    if (d.size() < 4)
        return;
    char enc = d[0];
    int pos = v22 ? 4 : skipString(d, 1, 0);
    if (pos >= d.size())
        return;
    int type = uchar(d[pos]);
    pos = skipString(d, pos + 1, enc);
    if (pos >= d.size())
        return;
    // Keep the first picture, unless a front cover comes later.
    if (tags.pictureType == 3 || (tags.pictureType >= 0 && type != 3))
        return;
    tags.picture = d.mid(pos);
    tags.pictureType = type;
}

void takeFrame(const QByteArray &id, const QByteArray &d, bool v22, Tags &tags)
{
    if (id == "TIT2" || id == "TT2")
        tags.title = frameText(d);
    else if (id == "TPE1" || id == "TP1")
        tags.artist = frameText(d);
    else if (id == "TPE2" || id == "TP2")
        tags.albumArtist = frameText(d);
    else if (id == "TALB" || id == "TAL")
        tags.album = frameText(d);
    else if (id == "TRCK" || id == "TRK")
        tags.number = frameText(d).section(QLatin1Char('/'), 0, 0).toInt();
    else if (id == "TLEN" || id == "TLE")
        tags.ms = frameText(d).toInt();
    else if (id == "APIC" || id == "PIC")
        takePicture(d, v22, tags);
}

bool wanted(const QByteArray &id, bool wantPicture)
{
    static const char *ids[] = {"TIT2", "TT2", "TPE1", "TP1", "TPE2", "TP2", "TALB", "TAL",
                                "TRCK", "TRK", "TLEN", "TLE"};
    for (unsigned i = 0; i < sizeof(ids) / sizeof(ids[0]); ++i) {
        if (id == ids[i])
            return true;
    }
    return wantPicture && (id == "APIC" || id == "PIC");
}

// Walks the frames of a tag body (after the 10-byte header) in `dev`,
// from its current position to `end`.
void readFrames(QIODevice *dev, qint64 end, int version, bool wantPicture, Tags &tags)
{
    const bool v22 = version == 2;
    const int headerSize = v22 ? 6 : 10;
    while (dev->pos() + headerSize <= end) {
        QByteArray h = dev->read(headerSize);
        if (h.size() < headerSize)
            return;
        const uchar *p = reinterpret_cast<const uchar *>(h.constData());
        if (p[0] == 0)
            return;  // padding: no more frames
        QByteArray id = h.left(v22 ? 3 : 4);
        for (int i = 0; i < id.size(); ++i) {
            char c = id[i];
            if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')))
                return;  // not a frame: broken tag or padding
        }
        qint64 size = v22 ? be24(p + 3) : version == 4 ? synchsafe(p + 4) : be32(p + 4);
        if (size <= 0 || dev->pos() + size > end)
            return;
        // v2.3 flags: compressed (0x80) or encrypted (0x40) in byte 9.
        // v2.4 flags: compressed 0x08, encrypted 0x04, unsynchronised 0x02,
        // data length indicator 0x01, all in byte 9.
        uchar format = v22 ? 0 : p[9];
        bool unreadable = version == 3 ? (format & 0xc0) : version == 4 ? (format & 0x0c) : false;
        if (unreadable || !wanted(id, wantPicture) || size > kMaxFrame) {
            dev->seek(dev->pos() + size);
            continue;
        }
        QByteArray d = dev->read(size);
        if (version == 4) {
            if (format & 0x02)
                d = deunsync(d);
            if ((format & 0x01) && d.size() >= 4)
                d = d.mid(4);
        }
        takeFrame(id, d, v22, tags);
    }
}

void readId3v2(QFile &file, bool wantPicture, Tags &tags)
{
    file.seek(0);
    QByteArray h = file.read(10);
    if (h.size() < 10 || !h.startsWith("ID3"))
        return;
    const uchar *p = reinterpret_cast<const uchar *>(h.constData());
    int version = p[3];
    if (version < 2 || version > 4)
        return;
    uchar flags = p[5];
    qint64 size = synchsafe(p + 6);
    qint64 end = qMin<qint64>(10 + size, file.size());

    if ((flags & 0x80) && version < 4) {
        // The whole tag is unsynchronised: undo it in memory, then read
        // the frames from there.
        QByteArray body = deunsync(file.read(qMin<qint64>(size, kMaxFrame)));
        QBuffer buf(&body);
        buf.open(QIODevice::ReadOnly);
        if (version == 3 && (flags & 0x40) && body.size() >= 4)
            buf.seek(4 + be32(reinterpret_cast<const uchar *>(body.constData())));
        readFrames(&buf, body.size(), version, wantPicture, tags);
        return;
    }

    if ((flags & 0x40) && version >= 3) {
        // Skip the extended header.
        QByteArray x = file.read(4);
        if (x.size() < 4)
            return;
        const uchar *xp = reinterpret_cast<const uchar *>(x.constData());
        file.seek(version == 4 ? 10 + synchsafe(xp) : 14 + be32(xp));
    }
    readFrames(&file, end, version, wantPicture, tags);
}

QString latin1Field(const QByteArray &d, int from, int len)
{
    QByteArray f = d.mid(from, len);
    int n = f.indexOf('\0');
    if (n >= 0)
        f.truncate(n);
    return QString::fromLatin1(f).trimmed();
}

void readId3v1(QFile &file, Tags &tags)
{
    if (file.size() < 128)
        return;
    file.seek(file.size() - 128);
    QByteArray d = file.read(128);
    if (d.size() < 128 || !d.startsWith("TAG"))
        return;
    if (tags.title.isEmpty())
        tags.title = latin1Field(d, 3, 30);
    if (tags.artist.isEmpty())
        tags.artist = latin1Field(d, 33, 30);
    if (tags.album.isEmpty())
        tags.album = latin1Field(d, 63, 30);
    if (tags.number == 0 && d[125] == 0 && d[126] != 0)
        tags.number = uchar(d[126]);
}

// A cover file QML can decode without running out of heap. Lists ask for
// it at a small size, and JPEGs are scaled down while they are decoded, so
// they may be large; PNGs and the rest are decoded in full first.
bool coverFits(QImageReader &reader)
{
    const QSize size = reader.size();
    if (!size.isValid() || size.isEmpty())
        return false;
    const qint64 pixels = qint64(size.width()) * size.height();
    const QByteArray format = reader.format().toLower();
    if (format == "jpeg" || format == "jpg")
        return pixels <= qint64(4096) * 4096;
    return pixels <= qint64(1024) * 1024;
}

bool coverFits(const QString &path)
{
    QImageReader reader(path);
    return coverFits(reader);
}

QString folderArt(const QDir &dir)
{
    static const char *names[] = {"folder.jpg", "cover.jpg", "front.jpg", "albumart.jpg",
                                  "folder.png", "cover.png"};
    const QStringList files = dir.entryList(QStringList() << "*.jpg" << "*.png", QDir::Files);
    for (unsigned i = 0; i < sizeof(names) / sizeof(names[0]); ++i) {
        foreach (const QString &f, files) {
            if (f.compare(QLatin1String(names[i]), Qt::CaseInsensitive) == 0) {
                const QString path = dir.filePath(f);
                if (coverFits(path))
                    return path;
            }
        }
    }
    return QString();
}

// One cover per album: the songs of an album share its folder and name.
QString albumKey(const QString &path, const QString &album)
{
    return QFileInfo(path).absolutePath().toLower() + QLatin1Char('|') + album.toLower();
}

QString sortKey(const QString &s)
{
    QString k = s.toLower();
    if (k.startsWith(QLatin1String("the ")))
        k = k.mid(4);
    return k;
}

bool trackLess(const LocalTrack &a, const LocalTrack &b)
{
    // Songs without an artist go last.
    if (a.artist.isEmpty() != b.artist.isEmpty())
        return b.artist.isEmpty();
    int c = sortKey(a.artist).compare(sortKey(b.artist));
    if (c)
        return c < 0;
    c = a.album.toLower().compare(b.album.toLower());
    if (c)
        return c < 0;
    if (a.number != b.number)
        return a.number < b.number;
    return a.title.toLower() < b.title.toLower();
}

}  // namespace

// --- scanner -----------------------------------------------------------------------

LibraryScanner::LibraryScanner(const QStringList &roots, const QList<LocalTrack> &known,
                               const QString &artDir, QObject *parent)
    : QThread(parent), m_roots(roots), m_artDir(artDir), m_abort(false)
{
    foreach (const LocalTrack &t, known)
        m_known.insert(t.path, t);
}

void LibraryScanner::run()
{
    QDir().mkpath(m_artDir);
    foreach (const QString &root, m_roots) {
        if (m_abort)
            return;
        if (QDir(root).exists())
            walk(root, 0);
    }
    // Songs read before their album's cover turned up get it now.
    for (int i = 0; i < m_result.size(); ++i) {
        LocalTrack &t = m_result[i];
        if (t.art.isEmpty() && !t.album.isEmpty())
            t.art = m_albumArt.value(albumKey(t.path, t.album));
    }
    std::sort(m_result.begin(), m_result.end(), trackLess);
}

void LibraryScanner::walk(const QString &path, int depth)
{
    if (depth > 12 || m_abort)
        return;
    QDir dir(path);
    const QFileInfoList entries = dir.entryInfoList(QDir::Files | QDir::Dirs | QDir::NoDotAndDotDot
                                                    | QDir::Readable, QDir::Name);
    QString art;
    bool artChecked = false;
    foreach (const QFileInfo &fi, entries) {
        if (m_abort)
            return;
        if (fi.isDir()) {
            if (!skipDir(fi.fileName()))
                walk(fi.filePath(), depth + 1);
        } else if (isMusicFile(fi.fileName())) {
            if (!artChecked) {
                art = folderArt(dir);
                artChecked = true;
            }
            addFile(fi.filePath(), art);
        }
    }
}

void LibraryScanner::addFile(const QString &path, const QString &folderArtFile)
{
    QFileInfo fi(path);
    const qint64 mtime = fi.lastModified().toMSecsSinceEpoch();

    // Unchanged since the last scan: keep what we read then. Its cover must
    // be one of ours (saved small) or this folder's checked one; a folder
    // cover from an older scan is read again, so it gets checked too.
    QHash<QString, LocalTrack>::const_iterator known = m_known.constFind(path);
    if (known != m_known.constEnd() && known->size == fi.size() && known->mtime == mtime
            && (known->art.isEmpty() || known->art == folderArtFile
                || (known->art.startsWith(m_artDir + QLatin1Char('/')) && QFile::exists(known->art)))) {
        m_result.append(*known);
        if (!known->art.isEmpty())
            m_albumArt.insert(albumKey(path, known->album), known->art);
        if (m_result.size() % 25 == 0)
            emit progress(m_result.size());
        return;
    }

    LocalTrack t;
    t.path = path;
    t.size = fi.size();
    t.mtime = mtime;

    Tags tags;
    QFile file(path);
    if (file.open(QIODevice::ReadOnly)) {
        // Read the cover only for an album we have no cover for yet.
        bool isMp3 = path.endsWith(QLatin1String(".mp3"), Qt::CaseInsensitive);
        if (isMp3) {
            // Peek at the names first, to know if the album needs a cover.
            Tags names;
            readId3v2(file, false, names);
            bool needPicture = folderArtFile.isEmpty()
                               && (names.album.isEmpty() || !m_albumArt.contains(albumKey(path, names.album)));
            if (needPicture)
                readId3v2(file, true, tags);
            else
                tags = names;
            readId3v1(file, tags);
        }
        file.close();
    }

    t.title = tags.title.isEmpty() ? fi.completeBaseName() : tags.title;
    t.artist = tags.artist.isEmpty() ? tags.albumArtist : tags.artist;
    t.album = tags.album;
    t.number = tags.number;
    t.ms = tags.ms;

    const QString key = albumKey(path, tags.album);
    if (!folderArtFile.isEmpty()) {
        t.art = folderArtFile;
    } else if (!tags.album.isEmpty() && m_albumArt.contains(key)) {
        t.art = m_albumArt.value(key);
    } else if (!tags.picture.isEmpty()) {
        // Save the cover small, so lists decode it quickly.
        QString out = m_artDir + QLatin1Char('/') + QString::number(qHash(tags.album.isEmpty() ? path : key), 16)
                      + QLatin1String(".jpg");
        // Check the size from the header before decoding: a full-size decode
        // of a large (or hostile) cover can exhaust the phone's heap. JPEGs,
        // the usual case, are scaled down while they are decoded; other
        // formats get the smaller limit folder covers have (coverFits).
        QBuffer buf(&tags.picture);
        buf.open(QIODevice::ReadOnly);
        QImageReader reader(&buf);
        if (coverFits(reader)) {
            const QSize full = reader.size();
            if (full.width() > 300 || full.height() > 300) {
                QSize small = full;  // Qt 4.7's QSize has scale(), not scaled()
                small.scale(300, 300, Qt::KeepAspectRatio);
                reader.setScaledSize(small);
            }
            QImage img = reader.read();
            if (!img.isNull() && img.save(out, "JPG", 85))
                t.art = out;
        }
        if (!t.art.isEmpty() && !tags.album.isEmpty())
            m_albumArt.insert(key, t.art);
    }

    m_result.append(t);
    if (m_result.size() % 25 == 0)
        emit progress(m_result.size());
}

// --- model -----------------------------------------------------------------------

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
