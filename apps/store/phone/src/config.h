#ifndef SYMSTORE_CONFIG_H
#define SYMSTORE_CONFIG_H

#include <QtCore/QObject>
#include <QtCore/QSettings>
#include <QtCore/QString>

// The manager's small persistent state: fetch path, relay address, which build it handed to
// the installer for each app, and the pinned relay certificate. QSettings lives in the app's
// private directory on Symbian.
class Config : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString version READ version CONSTANT)
    Q_PROPERTY(QString repo READ repo CONSTANT)
    Q_PROPERTY(QString selfId READ selfId CONSTANT)
public:
    explicit Config(QObject *parent = 0);

    QString version() const;
    QString repo() const;
    QString selfId() const;

    // Keys the QML side uses: mode (direct|relay), relayHost, relayPort, relayKey, autoCheck (1|0),
    // code/<appId> (the versionCode last handed to the installer).
    Q_INVOKABLE QString get(const QString &key, const QString &fallback = QString()) const;
    Q_INVOKABLE void set(const QString &key, const QString &value);
    Q_INVOKABLE void remove(const QString &key);

private:
    QSettings m_settings;
};

#endif
