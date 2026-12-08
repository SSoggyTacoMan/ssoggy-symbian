#include "config.h"
#include "version.h"

Config::Config(QObject *parent)
    : QObject(parent)
{
}

QString Config::version() const { return QLatin1String(STORE_VERSION); }
QString Config::repo() const { return QLatin1String(STORE_REPO); }
QString Config::selfId() const { return QLatin1String(STORE_SELF_ID); }

QString Config::get(const QString &key, const QString &fallback) const
{
    return m_settings.value(key, fallback).toString();
}

void Config::set(const QString &key, const QString &value)
{
    m_settings.setValue(key, value);
    m_settings.sync();
}

void Config::remove(const QString &key)
{
    m_settings.remove(key);
    m_settings.sync();
}
