#include "settings.h"

Settings::Settings(QObject *parent)
    : QObject(parent), m_store(QSettings::IniFormat, QSettings::UserScope, "Symspot", "Symspot")
{
}

QVariant Settings::value(const QString &key, const QVariant &fallback) const
{
    return m_store.value(key, fallback);
}

void Settings::setValue(const QString &key, const QVariant &value)
{
    if (m_store.value(key) == value)
        return;
    m_store.setValue(key, value);
    // Write now: the phone may kill the app at any time (low memory, red key
    // held, battery pull), and a lost pairing token means pairing again.
    m_store.sync();
    emit changed(key);
}

void Settings::remove(const QString &key)
{
    m_store.remove(key);
    m_store.sync();
    emit changed(key);
}
