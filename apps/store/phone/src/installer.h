#ifndef SYMSTORE_INSTALLER_H
#define SYMSTORE_INSTALLER_H

#include <QtCore/QObject>
#include <QtCore/QString>

// Hands a downloaded .sis to the system installer, which shows its own install prompt.
// The silent launcher is deliberately not used: the user always confirms.
class Installer : public QObject
{
    Q_OBJECT
public:
    explicit Installer(QObject *parent = 0);

    // Opens `path` in the installer. Refuses a file outside the download folder, anything that
    // isn't a .sis/.sisx, and a file whose sha256 no longer matches `sha256` (the folder is
    // public: another app could have swapped it since the download was verified).
    // True means the installer was started, not that the user accepted.
    Q_INVOKABLE bool install(const QString &path, const QString &sha256);
    Q_INVOKABLE QString lastError() const { return m_error; }

    Q_INVOKABLE QString downloadDir() const;
    // Free bytes where downloads go; negative when unknown.
    Q_INVOKABLE double freeBytes() const;
    // Deletes leftovers: every .part file and any .sis/.sisx older than a day.
    Q_INVOKABLE void cleanup();

private:
    bool openInInstaller(const QString &path);
    QString m_error;
};

#endif
