#ifndef SYMSPOT_SETTINGS_H
#define SYMSPOT_SETTINGS_H

#include <QObject>
#include <QSettings>
#include <QVariant>

// Persistent key/value settings for QML (relay address, pairing token,
// audio format, last tab...). Stored by QSettings in the app's private
// folder, which other apps can't read.
class Settings : public QObject
{
    Q_OBJECT
public:
    explicit Settings(QObject *parent = 0);

    Q_INVOKABLE QVariant value(const QString &key, const QVariant &fallback = QVariant()) const;
    Q_INVOKABLE void setValue(const QString &key, const QVariant &value);
    Q_INVOKABLE void remove(const QString &key);

signals:
    void changed(const QString &key);

private:
    QSettings m_store;
};

#endif
