// MP3 playback of the live stream through Qt Mobility's Audio element.
// Loaded only when "MP3" is chosen in Settings (see Store.qml).
import QtQuick 1.1
import QtMultimediaKit 1.1

Item {
    id: root
    property string status: "stopped"
    property int epoch: -1

    function sync(url, playing, newEpoch) {
        if (newEpoch !== epoch || audio.source != url) {
            // A skip or seek: start a fresh stream with the new audio.
            epoch = newEpoch;
            audio.stop();
            audio.source = url;
        }
        if (playing) {
            audio.play();
        } else {
            audio.pause();
        }
    }

    function stop() {
        audio.stop();
        audio.source = "";
        status = "stopped";
    }

    Audio {
        id: audio
        onStatusChanged: {
            if (status === Audio.Loading || status === Audio.Buffering || status === Audio.Stalled)
                root.status = "buffering";
            else if (status === Audio.Buffered || status === Audio.Loaded)
                root.status = playing ? "playing" : "paused";
            else if (status === Audio.EndOfMedia && source != "")
                play();  // the relay closed the stream: reconnect
        }
        onPlayingChanged: root.status = playing ? "playing" : (source != "" ? "paused" : "stopped")
        onError: root.status = "error"
    }
}
