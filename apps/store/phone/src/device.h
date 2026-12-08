#ifndef SYMSTORE_DEVICE_H
#define SYMSTORE_DEVICE_H

#include <QtCore/QString>

// Where downloads go and what the phone can hold. Everything platform-specific lives here.
namespace Device {

// Folder for downloaded .sis files, created on demand: E:/Symstore (mass memory, plenty of
// room) when the phone has an E: drive, else C:/Data/Symstore. Without Symbian: the temp dir.
QString downloadDir();

// Free bytes on the drive holding `dir`; -1 when unknown.
double freeBytes(const QString &dir);

// Lower-case hex SHA-256 of a file, "" if it can't be read.
QString sha256OfFile(const QString &path);

}

#endif
