#include "bundle.h"
#include "device.h"
#include "ed25519.h"
#include "sha256.h"
#include "version.h"

#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>

namespace {

// The manager's own private folder, as makesis lays it out for Symstore's UID3 (0xE5707E01).
const char BundleSubdir[] = "private/e5707e01/bundle";

QString findBundleDir()
{
#ifdef Q_OS_SYMBIAN
    // The install drive is the user's choice (C: or E:), so look at every drive for the folder.
    const QFileInfoList drives = QDir::drives();
    for (int i = 0; i < drives.size(); ++i) {
        const QString dir = drives.at(i).absoluteFilePath() + QLatin1String(BundleSubdir);
        if (QFile::exists(dir + QLatin1String("/catalog.json")))
            return dir;
    }
    return QString();
#else
    // Off the phone only for trying it out: SYMSTORE_BUNDLE_DIR names a folder laid out the same way.
    const QByteArray env = qgetenv("SYMSTORE_BUNDLE_DIR");
    if (!env.isEmpty() && QFile::exists(QString::fromLocal8Bit(env) + QLatin1String("/catalog.json")))
        return QString::fromLocal8Bit(env);
    return QString();
#endif
}

bool readSmall(const QString &path, QByteArray *out)
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly) || f.size() > 256 * 1024)
        return false;
    *out = f.readAll();
    return true;
}

}

Bundle::Bundle(QObject *parent)
    : QObject(parent), m_mismatch(false)
{
    const QString dir = findBundleDir();
    if (dir.isEmpty())
        return;
    QByteArray catalog, sig;
    if (!readSmall(dir + QLatin1String("/catalog.json"), &catalog)
        || !readSmall(dir + QLatin1String("/catalog.json.sig"), &sig)) {
        m_problem = QString::fromLatin1("catalog.json or catalog.json.sig cannot be read");
        return;
    }
    static const unsigned char publicKey[32] = STORE_CATALOG_PUBLIC_KEY;
    // Always signed: unlike a fetched catalog, a bundle is never taken without its signature.
    if (!verifyCatalogSignature(catalog.constData(), size_t(catalog.size()),
                                sig.constData(), size_t(sig.size()), publicKey)) {
        m_problem = QString::fromLatin1("the bundled catalog's signature is wrong");
        return;
    }
    m_dir = dir;
    m_catalog = QString::fromUtf8(catalog.constData(), catalog.size());
}

// A bare file name: no folder part, no "..", so a catalog can't point the copy anywhere else.
bool Bundle::plainName(const QString &file)
{
    return !file.isEmpty() && file.size() <= 64 && file != QLatin1String("..") && file != QLatin1String(".")
        && !file.contains(QLatin1Char('/')) && !file.contains(QLatin1Char('\\')) && !file.contains(QLatin1Char(':'));
}

bool Bundle::has(const QString &file, int size) const
{
    if (m_dir.isEmpty() || !plainName(file))
        return false;
    const QFileInfo info(m_dir + QLatin1Char('/') + file);
    return info.isFile() && info.size() == size;
}

QString Bundle::stage(const QString &file, int size, const QString &sha256)
{
    m_error.clear();
    m_mismatch = false;
    if (!has(file, size)) {
        m_error = QString::fromLatin1("This build is not in the copy bundled with Symstore.");
        return QString();
    }
    QFile in(m_dir + QLatin1Char('/') + file);
    if (!in.open(QIODevice::ReadOnly)) {
        m_error = QString::fromLatin1("Cannot read the bundled file.");
        return QString();
    }
    const QString target = Device::downloadDir() + QLatin1Char('/') + file;
    const QString part = target + QLatin1String(".part");
    QFile::remove(part);
    QFile out(part);
    if (!out.open(QIODevice::WriteOnly)) {
        m_error = QString::fromLatin1("Cannot write to the download folder.");
        return QString();
    }
    Sha256 hash;
    qint64 total = 0;
    char buf[8192];
    for (;;) {
        const qint64 n = in.read(buf, sizeof(buf));
        if (n < 0) {
            m_error = QString::fromLatin1("Cannot read the bundled file.");
            break;
        }
        if (n == 0)
            break;
        if (out.write(buf, n) != n) {
            m_error = QString::fromLatin1("The phone is out of space.");
            break;
        }
        hash.update(buf, size_t(n));
        total += n;
    }
    out.close();
    if (m_error.isEmpty()) {
        char hex[65];
        hash.finalHex(hex);
        if (total != size || QString::fromLatin1(hex) != sha256.toLower()) {
            m_error = QString::fromLatin1("The bundled file is not the one the catalog lists. Not installing it.");
            m_mismatch = true;
        }
    }
    if (!m_error.isEmpty()) {
        QFile::remove(part);
        return QString();
    }
    QFile::remove(target);
    if (!QFile::rename(part, target)) {
        QFile::remove(part);
        m_error = QString::fromLatin1("Cannot save %1").arg(file);
        return QString();
    }
    return target;
}
