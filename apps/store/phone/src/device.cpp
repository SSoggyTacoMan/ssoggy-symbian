#include "device.h"
#include "sha256.h"

#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>

#ifdef Q_OS_SYMBIAN
#include <f32file.h>
#endif

namespace Device {

QString downloadDir()
{
#ifdef Q_OS_SYMBIAN
    QString dir = QLatin1String("E:/Symstore");
    if (!QDir(QLatin1String("E:/")).exists())
        dir = QLatin1String("C:/Data/Symstore");
#else
    const QString dir = QDir::tempPath() + QLatin1String("/Symstore");
#endif
    QDir().mkpath(dir);
    return dir;
}

double freeBytes(const QString &dir)
{
#ifdef Q_OS_SYMBIAN
    const QString abs = QDir(dir).absolutePath();
    if (abs.size() < 2 || abs.at(1) != QLatin1Char(':'))
        return -1;
    TInt drive = 0;
    if (RFs::CharToDrive(TChar(abs.at(0).toUpper().unicode()), drive) != KErrNone)
        return -1;
    RFs fs;
    if (fs.Connect() != KErrNone)
        return -1;
    TVolumeInfo info;
    const TInt err = fs.Volume(info, drive);
    fs.Close();
    return err == KErrNone ? double(info.iFree) : -1;
#else
    Q_UNUSED(dir);
    return -1;
#endif
}

QString sha256OfFile(const QString &path)
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        return QString();
    Sha256 hash;
    char buf[8192];
    for (;;) {
        const qint64 n = f.read(buf, sizeof(buf));
        if (n < 0)
            return QString();
        if (n == 0)
            break;
        hash.update(buf, size_t(n));
    }
    char hex[65];
    hash.finalHex(hex);
    return QString::fromLatin1(hex);
}

}
