#include "mediakeys.h"

#include <QByteArray>
#include <QString>

#if defined(Q_OS_SYMBIAN) && !defined(SYMSPOT_NO_REMCON)
#include <playerinformationtarget.h>
#include <remcon/playertype.h>
#include <remconcoreapitarget.h>
#include <remconcoreapitargetobserver.h>
#include <remconinterfaceselector.h>
#include <remconmediainformationtarget.h>

class MediaKeysPrivate : public MRemConCoreApiTargetObserver,
                         public MRemConMediaInformationTargetObserver,
                         public MPlayerApplicationSettingsNotify
{
public:
    MediaKeysPrivate(MediaKeys *owner, bool native)
        : q(owner), iSelector(0), iTarget(0), iInfo(0), iPlayer(0),
          iCaps(0), iSettings(0), iEvents(0), iTrackId(0), iDurationMs(0),
          iState(MPlayerEventsObserver::EStopped)
    {
        if (!native)
            return;
        TRAPD(err, iSelector = CRemConInterfaceSelector::NewL());
        if (err != KErrNone) {
            iSelector = 0;
            return;
        }
        TRAP(err, iTarget = CRemConCoreApiTarget::NewL(*iSelector, *this));
        if (err != KErrNone)
            iTarget = 0;
        // Song info for Bluetooth (AVRCP 1.3). Optional: the keys work without it.
        TRAP(err, iInfo = CRemConMediaInformationTarget::NewL(*iSelector, *this));
        if (err != KErrNone)
            iInfo = 0;
        TRAP(err, iPlayer = CPlayerInfoTarget::NewL(*iSelector, iCaps, iSettings, iEvents, *this));
        if (err != KErrNone) {
            iPlayer = 0;
            iEvents = 0;
        }
        // Open as an audio player, like the built-in Music player, so RemCon
        // can route headset keys and song questions here. Fall back to a
        // plain target if this firmware refuses the typed form.
        _LIT8(KPlayerName, "Symspot");
        TRAP(err, iSelector->OpenTargetL(ERemConAudioPlayer, ERemConNoSubType, KPlayerName));
        if (err != KErrNone)
            TRAP(err, iSelector->OpenTargetL());
        if (err != KErrNone) {
            delete iSelector;  // owns the targets
            iSelector = 0;
            iTarget = 0;
            iInfo = 0;
            iPlayer = 0;
            iEvents = 0;
        }
    }

    ~MediaKeysPrivate() { delete iSelector; }

    bool ok() const { return iTarget != 0; }
    bool songInfo() const { return iInfo != 0 || iEvents != 0; }

    void setSong(quint64 id, const QString &title, const QString &artist,
                 const QString &album, int durationMs)
    {
        iValues[ETitleOfMedia - 1] = title.toUtf8();
        iValues[ENameOfArtist - 1] = artist.toUtf8();
        iValues[ENameOfAlbum - 1] = album.toUtf8();
        iValues[EPlayingTime - 1] = QByteArray::number(qMax(0, durationMs));
        const int oldDuration = iDurationMs;
        iDurationMs = qMax(0, durationMs);
        if (id == iTrackId) {
            // Same song, new length (it was unknown until the file loaded):
            // TrackChanged is the only call that carries the length.
            if (iEvents && id && iDurationMs != oldDuration)
                iEvents->TrackChanged(TUint64(id), TUint32(iDurationMs));
            return;
        }
        iTrackId = id;
        if (iEvents) {
            TUint64 track = id ? TUint64(id) : MPlayerEventsObserver::KNoTrackSelected;
            iEvents->TrackChanged(track, TUint32(iDurationMs));
        }
    }

    void setPlayState(int state, int positionMs)
    {
        if (!iEvents)
            return;
        MPlayerEventsObserver::TPlaybackStatus status = MPlayerEventsObserver::EStopped;
        if (state == MediaKeys::Playing)
            status = MPlayerEventsObserver::EPlaying;
        else if (state == MediaKeys::Paused)
            status = MPlayerEventsObserver::EPaused;
        if (status != iState) {
            iState = status;
            iEvents->PlaybackStatusChanged(status);
        }
        iEvents->SetPlaybackPosition(positionMs >= 0 ? TUint32(positionMs)
                                                     : MPlayerEventsObserver::KPlaybackPositionUnknown);
    }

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

    // A car stereo or headset asks for the song's details. Answer each
    // attribute it asked for (empty when unknown), then complete.
    void MrcmitoGetCurrentlyPlayingMetadata(TMediaAttributeIter &aAttributeIter)
    {
        TMediaAttributeId id;
        aAttributeIter.Start();
        while (aAttributeIter.Next(id)) {
            int i = int(id) - 1;
            if (i < 0 || i >= KMediaAttributeNum)
                continue;
            const QByteArray &value = iValues[i];
            // AttributeValue may keep a reference until Completed(), so the
            // descriptor lives in a member, not on the stack.
            iPtrs[i].Set(reinterpret_cast<const TUint8 *>(value.constData()), value.size());
            iInfo->AttributeValue(id, iPtrs[i]);
        }
        iInfo->Completed();
    }

    // No player settings (repeat, shuffle) are offered over Bluetooth.
    void MpasnSetPlayerApplicationValueL(const RArray<TInt> &, const RArray<TInt> &) {}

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
    CRemConCoreApiTarget *iTarget;              // owned by iSelector
    CRemConMediaInformationTarget *iInfo;       // owned by iSelector
    CPlayerInfoTarget *iPlayer;                 // owned by iSelector
    MPlayerCapabilitiesObserver *iCaps;         // owned by iPlayer
    MPlayerApplicationSettingsObserver *iSettings;
    MPlayerEventsObserver *iEvents;
    QByteArray iValues[KMediaAttributeNum];
    TPtrC8 iPtrs[KMediaAttributeNum];
    quint64 iTrackId;
    int iDurationMs;
    MPlayerEventsObserver::TPlaybackStatus iState;
};

#else

class MediaKeysPrivate
{
public:
    MediaKeysPrivate(MediaKeys *, bool) {}
    bool ok() const { return false; }
    bool songInfo() const { return false; }
    void setSong(quint64, const QString &, const QString &, const QString &, int) {}
    void setPlayState(int, int) {}
};

#endif

MediaKeys::MediaKeys(QObject *parent, bool native)
    : QObject(parent), d(new MediaKeysPrivate(this, native)), m_held(-1)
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

bool MediaKeys::songInfoAvailable() const
{
    return d->songInfo();
}

void MediaKeys::setSong(quint64 id, const QString &title, const QString &artist,
                        const QString &album, int durationMs)
{
    d->setSong(id, title, artist, album, durationMs);
}

void MediaKeys::setPlayState(PlayState state, int positionMs)
{
    d->setPlayState(state, positionMs);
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
