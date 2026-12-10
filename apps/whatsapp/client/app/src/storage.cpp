#include "storage.h"

#include <QDesktopServices>
#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QFileInfo>

Storage::Storage(QObject *parent)
    : QObject(parent)
{
}

QString Storage::cacheRoot()
{
    QString dir = QDesktopServices::storageLocation(QDesktopServices::CacheLocation);
    if (dir.isEmpty())
        dir = QDesktopServices::storageLocation(QDesktopServices::DataLocation);
    return dir;
}

double Storage::folderBytes(const QString &dir)
{
    if (dir.isEmpty())
        return 0;
    double total = 0;
    QDirIterator it(dir, QDir::Files | QDir::Hidden, QDirIterator::Subdirectories);
    while (it.hasNext()) {
        it.next();
        total += it.fileInfo().size();
    }
    return total;
}

double Storage::voiceBytes() const
{
    return folderBytes(QDesktopServices::storageLocation(QDesktopServices::DataLocation) + QLatin1String("/audio"));
}

double Storage::pictureBytes() const
{
    const QString root = cacheRoot();
    if (root.isEmpty())
        return 0;
    double total = 0;
    // RelayNam gives each QML network thread its own http<N> folder
    foreach (const QFileInfo &fi, QDir(root).entryInfoList(QStringList() << QLatin1String("http*"), QDir::Dirs | QDir::NoDotAndDotDot))
        total += folderBytes(fi.absoluteFilePath());
    return total;
}

void Storage::clearPictures()
{
    const QString root = cacheRoot();
    if (root.isEmpty())
        return;
    // QNetworkDiskCache copes with files vanishing under it: a missing entry is a cache miss,
    // and its size count is recomputed on the next expire().
    foreach (const QFileInfo &dir, QDir(root).entryInfoList(QStringList() << QLatin1String("http*"), QDir::Dirs | QDir::NoDotAndDotDot)) {
        QDirIterator it(dir.absoluteFilePath(), QDir::Files | QDir::Hidden, QDirIterator::Subdirectories);
        while (it.hasNext())
            QFile::remove(it.next());
    }
}
