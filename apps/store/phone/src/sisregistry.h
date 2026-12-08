#ifndef SYMSTORE_SISREGISTRY_H
#define SYMSTORE_SISREGISTRY_H

#include <QtCore/QObject>
#include <QtCore/QString>

// What is installed on the phone, asked of the system's SIS registry by package UID
// (an app's UID3, which is also its package UID). Qt 4.7 has no API for this.
class SisRegistry : public QObject
{
    Q_OBJECT
public:
    explicit SisRegistry(QObject *parent = 0);

    // "1.1.0" when installed, "" when not installed, "error:<code>" when the registry could not be read.
    // `uid3` is hex, "0xE1B3C4A2".
    Q_INVOKABLE QString installedVersion(const QString &uid3) const;
    // False off-device: installedVersion() then answers from SYMSTORE_FAKE_INSTALLED
    // ("0xE1B3C4A2=1.1.0,0xE5F07A01=0.2.0") so the UI can be tried on a desktop.
    Q_INVOKABLE bool onDevice() const;
};

#endif
