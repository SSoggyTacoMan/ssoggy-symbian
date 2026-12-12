#include "platform.h"

#include <QApplication>
#include <QClipboard>
#include <QDebug>
#include <QDesktopServices>
#include <QEvent>
#include <QInputMethodEvent>
#include <QKeyEvent>
#include <QUrl>

#ifdef Q_OS_SYMBIAN
#include <akndiscreetpopup.h>
#include <avkon.hrh>
#include <coemain.h>
#include <hwrmvibra.h>
#include <mdaaudiosampleplayer.h>
#include <mdaaudiotoneplayer.h>
#include <mproengengine.h>
#include <mproengprofile.h>
#include <mproengtones.h>
#include <mproengtonesettings.h>
#include <proengfactory.h>
#include <profile.hrh>
#include <f32file.h>
#include <w32std.h>

// Tapping a discreet popup brings this app (UID3 in Symchat.pro) to the front.
static const TUid KAppUid = { 0xE1B3C4A2 };

static TPtrC16 ptr(const QString &s)
{
    return TPtrC16(reinterpret_cast<const TUint16 *>(s.utf16()), s.length());
}

// Sounds a new message the way the built-in Messages app does, from the profile active right now:
// its message alert tone at its ringing volume, one short beep for "Beep once", and nothing for a
// silent profile or the "Silent" ringing type. Players are closed in their callbacks and deleted on
// the next play (or with Platform), never from inside their own callback.
class TonePlayer : public CBase, public MMdaAudioPlayerCallback, public MMdaAudioToneObserver
{
public:
    TonePlayer() : iPlayer(0), iBeeper(0), iVolume(5), iBusy(EFalse) {}

    ~TonePlayer()
    {
        delete iPlayer;
        delete iBeeper;
    }

    void PlayL()
    {
        if (iBusy)
            return;  // the previous message is still sounding
        delete iPlayer;
        iPlayer = 0;
        delete iBeeper;
        iBeeper = 0;

        MProEngEngine *engine = ProEngFactory::NewEngineL();
        CleanupReleasePushL(*engine);
        MProEngProfile *profile = engine->ActiveProfileL();
        CleanupReleasePushL(*profile);
        const MProEngToneSettings &settings = profile->ToneSettings();
        const TProfileRingingType type = settings.RingingType();
        const TBool silent = profile->IsSilent() || type == EProfileRingingTypeSilent;
        iVolume = settings.RingingVolume();  // 1..10
        TFileName tone(profile->ProfileTones().MessageAlertTone());
        CleanupStack::PopAndDestroy(2);  // profile, engine

        if (silent)
            return;
        if (type == EProfileRingingTypeBeepOnce) {
            iBeeper = CMdaAudioToneUtility::NewL(*this);
            iBeeper->PrepareToPlayTone(1000, TTimeIntervalMicroSeconds(150000));
        } else if (tone.Length() > 0) {
            iPlayer = CMdaAudioPlayerUtility::NewFilePlayerL(tone, *this);
        } else {
            return;  // message alert tone set to "None"
        }
        iBusy = ETrue;
    }

    // MMdaAudioPlayerCallback
    void MapcInitComplete(TInt aError, const TTimeIntervalMicroSeconds &)
    {
        if (aError != KErrNone) {
            Done();
            return;
        }
        iPlayer->SetVolume(iPlayer->MaxVolume() * iVolume / 10);
        iPlayer->Play();
    }
    void MapcPlayComplete(TInt) { Done(); }

    // MMdaAudioToneObserver
    void MatoPrepareComplete(TInt aError)
    {
        if (aError != KErrNone) {
            Done();
            return;
        }
        iBeeper->SetVolume(iBeeper->MaxVolume() * iVolume / 10);
        iBeeper->Play();
    }
    void MatoPlayComplete(TInt) { Done(); }

private:
    void Done()
    {
        if (iPlayer)
            iPlayer->Close();
        iBusy = EFalse;
    }

    CMdaAudioPlayerUtility *iPlayer;
    CMdaAudioToneUtility *iBeeper;
    TInt iVolume;
    TBool iBusy;
};
#endif

Platform::Platform(QObject *parent)
    : QObject(parent), m_active(true), m_composerEnterEnabled(false), m_callKeyEnabled(false), m_vibra(0), m_tone(0)
{
    qApp->installEventFilter(this);
}

Platform::~Platform()
{
#ifdef Q_OS_SYMBIAN
    delete m_vibra;
    delete m_tone;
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
    // The green key arrives as Key_Yes (EKeyYes); a dial key, where a phone has one, as Key_Call
    // (EKeyDial). Unhandled, the phone opens its call log.
    if (m_active && m_callKeyEnabled && event->type() == QEvent::KeyPress
            && (static_cast<QKeyEvent *>(event)->key() == Qt::Key_Yes
                || static_cast<QKeyEvent *>(event)->key() == Qt::Key_Call)) {
        if (!static_cast<QKeyEvent *>(event)->isAutoRepeat())
            emit callKey();
        return true;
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

void Platform::playTone()
{
#ifdef Q_OS_SYMBIAN
    if (!m_tone)
        m_tone = new TonePlayer;
    TRAPD(err, m_tone->PlayL());
    if (err != KErrNone)
        qDebug() << "message tone failed:" << err;  // e.g. the tone file was on a removed memory card
#else
    qDebug() << "message tone";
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

double Platform::freeSpaceMb(const QString &drive)
{
#ifdef Q_OS_SYMBIAN
    if (drive.isEmpty())
        return -1;
    TInt number;
    if (RFs::CharToDrive(TChar(drive.at(0).toUpper().unicode()), number) != KErrNone)
        return -1;
    RFs fs;
    if (fs.Connect() != KErrNone)
        return -1;
    TVolumeInfo info;
    const TInt err = fs.Volume(info, number);
    fs.Close();
    return err == KErrNone ? double(info.iFree) / (1024.0 * 1024.0) : -1;
#else
    Q_UNUSED(drive);
    return -1;
#endif
}

void Platform::copy(const QString &text)
{
    QApplication::clipboard()->setText(text);
}

bool Platform::openUrl(const QString &url)
{
    const QUrl u(url, QUrl::TolerantMode);
    const QString scheme = u.scheme().toLower();
    // Only what a message link can sensibly be: never file:, javascript: or app-specific schemes.
    if (scheme != QLatin1String("http") && scheme != QLatin1String("https")
            && scheme != QLatin1String("mailto") && scheme != QLatin1String("tel"))
        return false;
    // Qt's Symbian backend: http(s) to the Web browser, mailto to the Messaging editor, and
    // everything else to the platform scheme handler, which asks "Call <number>?" for tel.
    return QDesktopServices::openUrl(u);
}
