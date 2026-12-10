#ifndef PLATFORM_H
#define PLATFORM_H

#include <QObject>
#include <QString>

class CHWRMVibra;
class TonePlayer;

// Small native helpers for QML: foreground state, Belle discreet popups, message tone, vibration, clipboard,
// and handing links, phone numbers and e-mail addresses to the phone's own browser, dialler and mail.
class Platform : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool active READ active NOTIFY activeChanged)
    Q_PROPERTY(bool composerEnterEnabled READ composerEnterEnabled WRITE setComposerEnterEnabled)
    // While set, the green Call key emits callKey() instead of opening the phone's call log.
    Q_PROPERTY(bool callKeyEnabled READ callKeyEnabled WRITE setCallKeyEnabled)

public:
    explicit Platform(QObject *parent = 0);
    ~Platform();

    bool active() const { return m_active; }
    bool composerEnterEnabled() const { return m_composerEnterEnabled; }
    void setComposerEnterEnabled(bool enabled) { m_composerEnterEnabled = enabled; }
    bool callKeyEnabled() const { return m_callKeyEnabled; }
    void setCallKeyEnabled(bool enabled) { m_callKeyEnabled = enabled; }

    Q_INVOKABLE void notify(const QString &title, const QString &text);
    Q_INVOKABLE void vibrate(int ms);
    // The active profile's message alert tone, like the built-in Messages app: silent profiles stay silent.
    Q_INVOKABLE void playTone();
    Q_INVOKABLE void minimize();
    Q_INVOKABLE void copy(const QString &text);
    // Free space on a drive ("E:") in MB, or -1 when it cannot be read (Device Check).
    Q_INVOKABLE double freeSpaceMb(const QString &drive);
    // http(s) opens the Web browser, mailto the mail editor, tel the phone's own "Call?" flow.
    Q_INVOKABLE bool openUrl(const QString &url);

signals:
    void activeChanged();
    void composerEnter();
    void callKey();

protected:
    bool eventFilter(QObject *obj, QEvent *event);

private:
    bool m_active;
    bool m_composerEnterEnabled;
    bool m_callKeyEnabled;
    CHWRMVibra *m_vibra;
    TonePlayer *m_tone;
};

#endif
