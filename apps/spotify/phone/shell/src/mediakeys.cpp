#include "mediakeys.h"

#ifdef Q_OS_SYMBIAN
#include <remconcoreapitarget.h>
#include <remconcoreapitargetobserver.h>
#include <remconinterfaceselector.h>

class MediaKeysPrivate : public MRemConCoreApiTargetObserver
{
public:
    explicit MediaKeysPrivate(MediaKeys *owner) : q(owner), iSelector(0), iTarget(0)
    {
        TRAPD(err, {
            iSelector = CRemConInterfaceSelector::NewL();
            iTarget = CRemConCoreApiTarget::NewL(*iSelector, *this);
            iSelector->OpenTargetL();
        });
        if (err != KErrNone) {
            delete iSelector;  // owns iTarget
            iSelector = 0;
            iTarget = 0;
        }
    }

    ~MediaKeysPrivate() { delete iSelector; }

    bool ok() const { return iTarget != 0; }

    void MrccatoCommand(TRemConCoreApiOperationId aOperationId,
                        TRemConCoreApiButtonAction aButtonAct)
    {
        int key = -1;
        switch (aOperationId) {
        case ERemConCoreApiVolumeUp: key = MediaKeys::VolumeUp; break;
        case ERemConCoreApiVolumeDown: key = MediaKeys::VolumeDown; break;
        case ERemConCoreApiPausePlayFunction: key = MediaKeys::PlayPause; break;
        case ERemConCoreApiPause: key = MediaKeys::Pause; break;
        case ERemConCoreApiStop: key = MediaKeys::Stop; break;
        case ERemConCoreApiForward: key = MediaKeys::Next; break;
        case ERemConCoreApiBackward: key = MediaKeys::Previous; break;
        default: return;
        }
        q->handle(key, action(aButtonAct));
    }

    void MrccatoPlay(TRemConCoreApiPlaybackSpeed, TRemConCoreApiButtonAction aButtonAct)
    {
        q->handle(MediaKeys::Play, action(aButtonAct));
    }

private:
    static int action(TRemConCoreApiButtonAction a)
    {
        if (a == ERemConCoreApiButtonPress)
            return MediaKeys::Press;
        if (a == ERemConCoreApiButtonRelease)
            return MediaKeys::Release;
        return MediaKeys::Click;
    }

    MediaKeys *q;
    CRemConInterfaceSelector *iSelector;
    CRemConCoreApiTarget *iTarget;
};

#else

class MediaKeysPrivate
{
public:
    explicit MediaKeysPrivate(MediaKeys *) {}
    bool ok() const { return false; }
};

#endif

MediaKeys::MediaKeys(QObject *parent)
    : QObject(parent), d(new MediaKeysPrivate(this)), m_held(-1)
{
    connect(&m_repeat, SIGNAL(timeout()), this, SLOT(repeat()));
}

MediaKeys::~MediaKeys()
{
    delete d;
}

bool MediaKeys::available() const
{
    return d->ok();
}

void MediaKeys::handle(int key, int action)
{
    bool volume = key == VolumeUp || key == VolumeDown;
    if (action == Release) {
        m_repeat.stop();
        m_held = -1;
        return;
    }
    fire(key);
    if (action == Press && volume) {
        // Holding a volume key keeps stepping, like the phone's own volume.
        m_held = key;
        m_repeat.start(400);
    }
}

void MediaKeys::repeat()
{
    if (m_held < 0) {
        m_repeat.stop();
        return;
    }
    m_repeat.setInterval(150);
    fire(m_held);
}

void MediaKeys::fire(int key)
{
    switch (key) {
    case VolumeUp: emit volumeUp(); break;
    case VolumeDown: emit volumeDown(); break;
    case PlayPause: emit playPause(); break;
    case Play: emit play(); break;
    case Pause: emit pause(); break;
    case Stop: emit stop(); break;
    case Next: emit next(); break;
    case Previous: emit previous(); break;
    }
}
