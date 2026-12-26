// Plays podcasts. Loaded through a Loader, so a phone without QtMultimediaKit only misses this.
// It never sets `position`: on Belle that can end all sound until the phone restarts.
import QtQuick 1.1
import QtMultimediaKit 1.1

Item {
    id: player
    property int entryId: 0
    property bool playing: audio.playing && !audio.paused
    property int position: audio.position
    property int length: audio.duration
    signal failed

    function toggle(id, url) {
        if (id !== entryId) {
            audio.stop();
            entryId = id;
            audio.source = url;
            audio.play();
        } else if (playing) {
            audio.pause();
        } else {
            audio.play();
        }
    }
    function stop() {
        audio.stop();
        audio.source = "";
        entryId = 0;
    }

    Audio {
        id: audio
        onError: {
            player.stop();
            player.failed();
        }
    }
}
