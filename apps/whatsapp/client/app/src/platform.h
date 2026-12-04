#ifndef PLATFORM_H
#define PLATFORM_H

#include <QObject>
#include <QString>

class CHWRMVibra;

// Small native helpers for QML: foreground state, Belle discreet popups, vibration, clipboard.
class Platform : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool active READ active NOTIFY activeChanged)

public:
    explicit Platform(QObject *parent = 0);
    ~Platform();

    bool active() const { return m_active; }

    Q_INVOKABLE void notify(const QString &title, const QString &text);
    Q_INVOKABLE void vibrate(int ms);
    Q_INVOKABLE void minimize();
    Q_INVOKABLE void copy(const QString &text);

signals:
    void activeChanged();

protected:
    bool eventFilter(QObject *obj, QEvent *event);

private:
    bool m_active;
    CHWRMVibra *m_vibra;
};

#endif
