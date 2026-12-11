// Finding the phone's music files and reading their tags and covers, in a
// background thread (split from locallibrary.cpp).
#include "libraryscanner.h"

#include "id3tags.h"

#include <QBuffer>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImage>
#include <QImageReader>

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

namespace {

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

    id3::Tags tags;
    QFile file(path);
    if (file.open(QIODevice::ReadOnly)) {
        // Read the cover only for an album we have no cover for yet.
        bool isMp3 = path.endsWith(QLatin1String(".mp3"), Qt::CaseInsensitive);
        if (isMp3) {
            // Peek at the names first, to know if the album needs a cover.
            id3::Tags names;
            id3::readV2(file, false, names);
            bool needPicture = folderArtFile.isEmpty()
                               && (names.album.isEmpty() || !m_albumArt.contains(albumKey(path, names.album)));
            if (needPicture)
                id3::readV2(file, true, tags);
            else
                tags = names;
            id3::readV1(file, tags);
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
