#include "platform.h"

#include <QApplication>
#include <QClipboard>
#include <QDebug>
#include <QEvent>
#include <QInputMethodEvent>
#include <QKeyEvent>

#ifdef Q_OS_SYMBIAN
#include <akndiscreetpopup.h>
#include <avkon.hrh>
#include <coemain.h>
#include <hwrmvibra.h>
#include <w32std.h>

// Tapping a discreet popup brings this app (UID3 in Symchat.pro) to the front.
static const TUid KAppUid = { 0xE1B3C4A2 };

static TPtrC16 ptr(const QString &s)
{
    return TPtrC16(reinterpret_cast<const TUint16 *>(s.utf16()), s.length());
}
#endif

Platform::Platform(QObject *parent)
    : QObject(parent), m_active(true), m_composerEnterEnabled(false), m_vibra(0)
{
    qApp->installEventFilter(this);
}

Platform::~Platform()
{
#ifdef Q_OS_SYMBIAN
    delete m_vibra;
#endif
}

bool Platform::eventFilter(QObject *obj, QEvent *event)
{
    if (obj == qApp && (event->type() == QEvent::ApplicationActivate || event->type() == QEvent::ApplicationDeactivate)) {
        const bool now = event->type() == QEvent::ApplicationActivate;
        if (now != m_active) {
            m_active = now;
            emit activeChanged();
        }
    }
    // The Symbian TextArea's inner editor consumes Return before its QML wrapper sees it.
    if (m_active && m_composerEnterEnabled) {
        bool enter = false;
        if (event->type() == QEvent::KeyPress) {
            const int key = static_cast<QKeyEvent *>(event)->key();
            enter = key == Qt::Key_Return || key == Qt::Key_Enter;
        } else if (event->type() == QEvent::InputMethod) {
            const QString commit = static_cast<QInputMethodEvent *>(event)->commitString();
            enter = commit == QLatin1String("\n") || commit == QLatin1String("\r");
        }
        if (enter) {
            emit composerEnter();
            return true;
        }
    }
    return QObject::eventFilter(obj, event);
}

void Platform::notify(const QString &title, const QString &text)
{
#ifdef Q_OS_SYMBIAN
    const QString t = title.left(60);
    const QString b = text.left(120);
    TRAP_IGNORE(CAknDiscreetPopup::ShowGlobalPopupL(
        ptr(t), ptr(b), KAknsIIDNone, KNullDesC, 0, 0,
        KAknDiscreetPopupDurationLong | KAknDiscreetPopupLightsOn, 0, NULL, KAppUid));
#else
    qDebug() << "notify:" << title << text;
#endif
}

void Platform::vibrate(int ms)
{
#ifdef Q_OS_SYMBIAN
    if (!m_vibra) {
        TRAPD(err, m_vibra = CHWRMVibra::NewL());
        if (err != KErrNone) {
            m_vibra = 0;
            return;
        }
    }
    TRAP_IGNORE(m_vibra->StartVibraL(ms));
#else
    qDebug() << "vibrate" << ms;
#endif
}

void Platform::minimize()
{
#ifdef Q_OS_SYMBIAN
    // Send the app to the background; it keeps polling so notifications still arrive.
    CCoeEnv::Static()->RootWin().SetOrdinalPosition(-1);
#else
    qDebug() << "minimize";
#endif
}

void Platform::copy(const QString &text)
{
    QApplication::clipboard()->setText(text);
}
