// Plays one music file from the phone through Qt Mobility's Audio element.
// Store.qml loads this on first use (like Mp3Player), so a phone without
// Qt Mobility's multimedia still runs everything else.
import QtQuick 1.1
import QtMultimediaKit 1.1

Item {
    id: root
    // stopped | buffering | playing | paused | error
    property string status: "stopped"
    property int position: 0
    property int duration: audio.duration > 0 ? audio.duration : 0
    property real volume: 0.8
    property string errorString: ""

    // What Symspot wants; anything else is the phone's doing (a call).
    property bool wanted: false
    property bool switching: false

    signal ended()
    signal failed(string message)
    signal interrupted()

    function load(url, play) {
        switching = true;
        wanted = play;
        errorString = "";
        position = 0;
        audio.stop();
        audio.source = url;
        if (play)
            audio.play();
        switching = false;
        update();
    }

    function play() {
        wanted = true;
        audio.play();
        update();
    }

    function pause() {
        wanted = false;
        audio.pause();
        update();
    }

    function stop() {
        wanted = false;
        switching = true;
        audio.stop();
        audio.source = "";
        switching = false;
        position = 0;
        status = "stopped";
    }

    function seek(ms) {
        if (audio.seekable)
            audio.position = Math.max(0, ms);
        position = Math.max(0, ms);
    }

    // Read the play position (Store does this twice a second while playing).
    function poll() {
        position = audio.position;
    }

    function update() {
        if (errorString !== "")
            status = "error";
        else if (audio.playing && !audio.paused)
            status = audio.status === Audio.Loading || audio.status === Audio.Buffering
                     || audio.status === Audio.Stalled ? "buffering" : "playing";
        else
            status = audio.source != "" ? "paused" : "stopped";
    }

    Audio {
        id: audio
        volume: root.volume

        onStatusChanged: {
            if (status === Audio.EndOfMedia && root.wanted && !root.switching) {
                root.ended();
            } else if (status === Audio.InvalidMedia && root.errorString === "") {
                // Some files report only this, some only onError, some both:
                // errorString (cleared by load()) lets one failed() through.
                root.errorString = "This file can't be played.";
                root.failed(root.errorString);
            }
            root.update();
        }
        onPlayingChanged: {
            root.update();
            if ((!playing || paused) && root.wanted && !root.switching)
                interruptCheck.restart();
        }
        onPausedChanged: {
            root.update();
            if (paused && root.wanted && !root.switching)
                interruptCheck.restart();
        }
        onError: {
            // `error` here is the signal's argument.
            if (error !== Audio.NoError && root.errorString === "") {
                root.errorString = audio.errorString !== "" ? audio.errorString : "This file can't be played.";
                root.failed(root.errorString);
            }
            root.update();
        }
    }

    // The sound stopped but Symspot didn't stop it: a call or an alarm took
    // it (the end of a song also stops it, so wait a moment and look again).
    Timer {
        id: interruptCheck
        interval: 400
        onTriggered: {
            if (root.wanted && (!audio.playing || audio.paused) && audio.status !== Audio.EndOfMedia
                    && root.errorString === "") {
                root.wanted = false;
                root.interrupted();
            }
        }
    }
}
