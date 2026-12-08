#include "sisregistry.h"

#include <QtCore/QStringList>

#ifdef Q_OS_SYMBIAN
#include <swi/sisregistrysession.h>
#include <swi/sisregistryentry.h>
#endif

SisRegistry::SisRegistry(QObject *parent)
    : QObject(parent)
{
}

bool SisRegistry::onDevice() const
{
#ifdef Q_OS_SYMBIAN
    return true;
#else
    return false;
#endif
}

#ifdef Q_OS_SYMBIAN
// KErrNone and the version, or KErrNotFound when no package has that UID.
static TInt lookupVersion(TUint32 uid, TVersion &version)
{
    Swi::RSisRegistrySession session;
    TInt err = session.Connect();
    if (err != KErrNone)
        return err;
    Swi::RSisRegistryEntry entry;
    err = entry.Open(session, TUid::Uid(uid));
    if (err == KErrNone) {
        TRAP(err, version = entry.VersionL());
        entry.Close();
    }
    session.Close();
    return err;
}
#endif

QString SisRegistry::installedVersion(const QString &uid3) const
{
    bool ok = false;
    QString hex = uid3.trimmed();
    if (hex.startsWith(QLatin1String("0x"), Qt::CaseInsensitive))
        hex = hex.mid(2);
    const quint32 uid = hex.toUInt(&ok, 16);
    if (!ok || uid == 0)
        return QString::fromLatin1("error:uid");
#ifdef Q_OS_SYMBIAN
    TVersion v;
    const TInt err = lookupVersion(uid, v);
    if (err == KErrNotFound)
        return QString();
    if (err != KErrNone)
        return QString::fromLatin1("error:%1").arg(int(err));
    return QString::fromLatin1("%1.%2.%3").arg(int(v.iMajor)).arg(int(v.iMinor)).arg(int(v.iBuild));
#else
    const QStringList pairs = QString::fromLocal8Bit(qgetenv("SYMSTORE_FAKE_INSTALLED")).split(QLatin1Char(','), QString::SkipEmptyParts);
    for (int i = 0; i < pairs.size(); ++i) {
        const QStringList kv = pairs.at(i).split(QLatin1Char('='));
        if (kv.size() != 2)
            continue;
        QString k = kv.at(0).trimmed();
        if (k.startsWith(QLatin1String("0x"), Qt::CaseInsensitive))
            k = k.mid(2);
        if (k.toUInt(0, 16) == uid)
            return kv.at(1).trimmed();
    }
    return QString();
#endif
}
