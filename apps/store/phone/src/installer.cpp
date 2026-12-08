#include "installer.h"
#include "device.h"

#include <QtCore/QDateTime>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QUrl>
#include <QtGui/QDesktopServices>

#ifdef Q_OS_SYMBIAN
#include <apgcli.h>
#endif

Installer::Installer(QObject *parent)
    : QObject(parent)
{
}

QString Installer::downloadDir() const
{
    return Device::downloadDir();
}

double Installer::freeBytes() const
{
    return Device::freeBytes(Device::downloadDir());
}

bool Installer::openInInstaller(const QString &path)
{
    // Qt's Symbian backend opens a file with its registered handler, which for .sis is the installer.
    if (QDesktopServices::openUrl(QUrl::fromLocalFile(path)))
        return true;
#ifdef Q_OS_SYMBIAN
    // Fallback: ask the application architecture server to start the document directly.
    const QString native = QDir::toNativeSeparators(path);
    RApaLsSession ls;
    if (ls.Connect() != KErrNone)
        return false;
    TThreadId thread;
    const TPtrC16 name(reinterpret_cast<const TUint16 *>(native.utf16()), native.length());
    const TInt err = ls.StartDocument(name, thread);
    ls.Close();
    return err == KErrNone;
#else
    return false;
#endif
}

bool Installer::install(const QString &path, const QString &sha256)
{
    m_error.clear();
    const QFileInfo info(path);
    const QString suffix = info.suffix().toLower();
    if (suffix != QLatin1String("sis") && suffix != QLatin1String("sisx")) {
        m_error = QString::fromLatin1("Not an installer file");
        return false;
    }
    if (!info.exists() || info.canonicalPath() != QFileInfo(Device::downloadDir()).canonicalFilePath()) {
        m_error = QString::fromLatin1("The file is not in the download folder");
        return false;
    }
    if (sha256.isEmpty() || Device::sha256OfFile(info.canonicalFilePath()) != sha256.toLower()) {
        m_error = QString::fromLatin1("The file changed after it was checked. Download it again.");
        return false;
    }
    if (!openInInstaller(info.canonicalFilePath())) {
        m_error = QString::fromLatin1("The phone would not open the installer");
        return false;
    }
    return true;
}

void Installer::cleanup()
{
    const QDir dir(Device::downloadDir());
    const QFileInfoList files = dir.entryInfoList(QDir::Files);
    const QDateTime cutoff = QDateTime::currentDateTime().addDays(-1);
    for (int i = 0; i < files.size(); ++i) {
        const QFileInfo &f = files.at(i);
        const QString suffix = f.suffix().toLower();
        if (suffix == QLatin1String("part")
            || ((suffix == QLatin1String("sis") || suffix == QLatin1String("sisx")) && f.lastModified() < cutoff))
            QFile::remove(f.absoluteFilePath());
    }
}
