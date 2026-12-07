#ifndef PLATFORM_H
#define PLATFORM_H

#include <QObject>
#include <QString>

class CHWRMVibra;
class TonePlayer;

// Small native helpers for QML: foreground state, Belle discreet popups, message tone, vibration, clipboard.
class Platform : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool active READ active NOTIFY activeChanged)
    Q_PROPERTY(bool composerEnterEnabled READ composerEnterEnabled WRITE setComposerEnterEnabled)

public:
    explicit Platform(QObject *parent = 0);
    ~Platform();

    bool active() const { return m_active; }
    bool composerEnterEnabled() const { return m_composerEnterEnabled; }
    void setComposerEnterEnabled(bool enabled) { m_composerEnterEnabled = enabled; }

    Q_INVOKABLE void notify(const QString &title, const QString &text);
    Q_INVOKABLE void vibrate(int ms);
    // The active profile's message alert tone, like the built-in Messages app: silent profiles stay silent.
    Q_INVOKABLE void playTone();
    Q_INVOKABLE void minimize();
    Q_INVOKABLE void copy(const QString &text);

signals:
    void activeChanged();
    void composerEnter();

protected:
    bool eventFilter(QObject *obj, QEvent *event);

private:
    bool m_active;
    bool m_composerEnterEnabled;
    CHWRMVibra *m_vibra;
    TonePlayer *m_tone;
};

#endif
