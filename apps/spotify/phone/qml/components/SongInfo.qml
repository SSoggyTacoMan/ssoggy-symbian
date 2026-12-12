// "Stats for nerds": hold the "Playing on" line on Now Playing to see what
// is playing, where, in what format, and how the phone keeps in step with
// the relay. Idea and layout from BitChord (GPL-3.0) `SongInfoDialog.kt`;
// see NOTICE.md. The numbers are Symspot's own.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/haptic.js" as Haptic

Item {
    id: info
    property Item store
    // The lyrics model of the page showing this, if it has one.
    property Item lyrics: null
    // A round trip to the relay, measured each time this opens (-1: waiting).
    property int rttMs: -1

    function open() {
        Haptic.play("expand");
        rttMs = -1;
        measure();
        fill();
        dialog.open();
    }

    // One cheap public request (GET /v1/health answers at once), only while
    // the dialog is open: no timer keeps measuring in the background.
    function measure() {
        var started = new Date().getTime();
        Relay.get("/v1/health", function (err) {
            info.rttMs = err ? -2 : new Date().getTime() - started;
            if (dialog.status === DialogStatus.Open || dialog.status === DialogStatus.Opening)
                info.fill();
        });
    }

    function add(label, value) {
        rows.append({header: false, label: label, value: "" + value});
    }

    function section(title) {
        rows.append({header: true, label: title, value: ""});
    }

    function fill() {
        var s = store;
        var t = s.track;
        rows.clear();
        if (t) {
            section("Song");
            add("Title", t.name);
            add("Artists", t.artists || "–");
            if (t.album)
                add("Album", t.album);
            add("Length", Util.formatTime(t.ms));
            add("Explicit", t.explicit ? "Yes" : "No");
            add("URI", t.uri);
        }
        section("Device");
        if (s.device) {
            add("Name", s.device.name + (s.phoneIsPlayer ? " (this phone)" : ""));
            if (s.device.type)
                add("Type", s.device.type);
            add("Volume", s.volume >= 0 ? s.volume + "%" : "Can't be set");
        } else {
            add("Name", "Nothing playing");
        }
        if (s.phoneIsPlayer) {
            section("Audio on this phone");
            var mp3 = s.playFormat === "mp3";
            add("Format", mp3 ? "MP3" : "PCM, 44.1 kHz 16-bit stereo");
            // PCM: 44100 × 16 bit × 2 channels. MP3: the relay's ffmpeg -b:a 160k.
            add("Bitrate", mp3 ? "160 kbps" : "1411 kbps");
            add("Status", s.audioStatus);
            if (!mp3)
                add("Buffer", s.audioLatencyMs + " ms");
        }
        section("Sync");
        add("Epoch", s.epoch);
        add("Clock offset", Math.round(s.clockOffset) + " ms");
        add("Round trip", rttMs >= 0 ? rttMs + " ms" : rttMs === -2 ? "Failed" : "Measuring…");
        section("Connection");
        add("Relay", s.base);
        add("Encrypted (TLS)", s.secure ? "Yes" : "No");
        add("Network", s.remote ? "Across the internet" : "Local network");
        if (lyrics && lyrics.status === "ready") {
            section("Lyrics");
            add("Source", lyrics.source || "–");
            add("Synced", lyrics.synced ? "Yes" : "No");
            add("Offset", (lyrics.offsetMs > 0 ? "+" : "") + lyrics.offsetMs + " ms");
        }
    }

    ListModel { id: rows }

    CommonDialog {
        id: dialog
        titleText: "Song info"
        buttonTexts: ["Close"]

        content: Flickable {
            width: parent.width
            // 340 in portrait; Now Playing can turn, and a landscape screen
            // has room for less once the title and button are in.
            height: Math.min(table.height + 2 * platformStyle.paddingMedium, 340, screen.height - 200)
            contentHeight: table.height + 2 * platformStyle.paddingMedium
            clip: true
            flickableDirection: Flickable.VerticalFlick

            Column {
                id: table
                x: platformStyle.paddingLarge
                y: platformStyle.paddingMedium
                width: parent.width - 2 * platformStyle.paddingLarge
                spacing: 4

                Repeater {
                    model: rows
                    delegate: Item {
                        width: table.width
                        height: model.header ? heading.paintedHeight + 10
                                             : Math.max(key.paintedHeight, val.paintedHeight)

                        Text {
                            textFormat: Text.PlainText   // remote string: never auto-detect rich text
                            id: heading
                            anchors.bottom: parent.bottom
                            visible: model.header
                            color: "#1db954"
                            font.family: platformStyle.fontFamilyRegular
                            font.pixelSize: platformStyle.fontSizeSmall
                            font.bold: true
                            text: model.header ? model.label : ""
                        }

                        Text {
                            textFormat: Text.PlainText   // remote string: never auto-detect rich text
                            id: key
                            width: parent.width * 0.38
                            visible: !model.header
                            color: platformStyle.colorNormalMid
                            font.family: platformStyle.fontFamilyRegular
                            font.pixelSize: platformStyle.fontSizeSmall
                            text: model.header ? "" : model.label
                        }

                        Text {
                            textFormat: Text.PlainText   // remote string: never auto-detect rich text
                            id: val
                            anchors.left: key.right
                            anchors.right: parent.right
                            visible: !model.header
                            wrapMode: Text.WrapAnywhere
                            color: platformStyle.colorNormalLight
                            font.family: platformStyle.fontFamilyRegular
                            font.pixelSize: platformStyle.fontSizeSmall
                            text: model.header ? "" : model.value
                        }
                    }
                }
            }
        }
    }
}
