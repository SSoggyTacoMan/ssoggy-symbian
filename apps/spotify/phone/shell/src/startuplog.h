#ifndef SYMSPOT_STARTUPLOG_H
#define SYMSPOT_STARTUPLOG_H

#include <QDir>
#include <QFile>
#include <QObject>
#include <QString>

// Symspot's own files go to the mass memory, which has room.
inline QString dataDir()
{
    if (QDir(QLatin1String("E:/")).exists())
        return QLatin1String("E:/Data/Symspot");
    return QDir::tempPath() + QLatin1String("/symspot");
}

// E:\Data\Symspot\startup.log, rewritten at every launch. Each step writes its line before it
// runs, so if Symspot closes before its window shows, the last line names the step it died in.
// The UI's outcome ("ui loaded" or "ui failed") is written once QML loading has finished.
inline void startupStep(const char *what)
{
    static bool first = true;
    QDir().mkpath(dataDir());
    QFile file(dataDir() + QLatin1String("/startup.log"));
    if (!file.open(first ? (QIODevice::WriteOnly | QIODevice::Truncate) : (QIODevice::WriteOnly | QIODevice::Append)))
        return;
    first = false;
    file.write(what);
    file.write("\n");
    file.flush();
}

// Writes one startup.log line when its slot runs (a QTimer target).
class StartupMarker : public QObject
{
    Q_OBJECT
public:
    explicit StartupMarker(const char *what) : m_what(what) {}
public slots:
    void write() const { startupStep(m_what); }
private:
    const char *m_what;
};

#endif
