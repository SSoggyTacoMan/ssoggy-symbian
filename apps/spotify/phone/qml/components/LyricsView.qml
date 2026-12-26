// The scrolling lyrics on Now Playing: the sung line held a third of the way
// down, the others fading with distance from it. Tap a line to jump there;
// drag to read ahead, and the list follows the song again 3 s after you let go.
//
// In a duet the second singer's lines sit on the right, and a background vocal
// is a smaller, dimmer line under the one it answers.
//
// Constants and behaviour from BitChord's PlayerLyrics.kt (GPL-3.0), cut down
// to what Qt Quick 1.1 can draw on an N8: no blur, no per-word sweep.
import QtQuick 1.1
import "../js/haptic.js" as Haptic
import "../js/util.js" as Util

Item {
    id: view
    property Item lyrics
    property Item store

    // How a line reads by its distance from the sung one (LINE_FALLOFF_ALPHA_PHONE).
    property variant falloff: [1, 0.74, 0.6, 0.48, 0.4, 0.34]
    property real inactiveScale: 0.98   // INACTIVE_SCALE
    property real pressedScale: 0.96    // PRESSED_SCALE
    property real browsingAlpha: 0.8    // BROWSING_ALPHA
    property real gapDotRest: 0.25      // GAP_DOT_REST
    property real gapRestScale: 0.76    // GAP_REST_SCALE
    property int settleMs: 400          // LYRIC_SETTLE_MS
    property real backingScale: 0.94    // BACKING_SCALE
    property real backingAlpha: 0.72    // BACKING_ALPHA
    property real duetWidth: 0.86       // leaves the other singer's side visibly empty

    // A finger is reading ahead: don't pull the list back yet.
    property bool browsing: false
    property bool synced: lyrics.synced && lyrics.status === "ready"
    property bool showLines: lyrics.status === "ready"

    signal backgroundClicked()

    function alphaFor(i) {
        if (!synced)
            return 0.9;
        if (i === lyrics.index)
            return 1;
        if (browsing)
            return browsingAlpha;
        var d = Math.abs(i - Math.max(0, lyrics.index));
        return d < falloff.length ? falloff[d] : falloff[falloff.length - 1];
    }

    // Scroll so line `i` sits a third of the way down.
    function follow(animated) {
        if (!synced || browsing || height <= 0)
            return;
        var item = flick.itemAtIndex(Math.max(0, lyrics.leadIndex));
        if (!item)
            return;
        var target = item.y - flick.height / 3;
        target = Math.max(0, Math.min(target, flick.contentHeight - flick.height));
        if (animated && visible) {
            scroll.to = target;
            scroll.restart();
        } else {
            scroll.stop();
            flick.contentY = target;
        }
    }

    Connections {
        target: view.lyrics
        onLeadIndexChanged: view.follow(true)
        onLinesChanged: {
            view.browsing = false;
            scroll.stop();
            flick.contentY = 0;
            view.follow(false);
        }
    }
    onVisibleChanged: if (visible) follow(false)
    onHeightChanged: follow(false)

    // A ListView, not Flickable+Column+Repeater: a long song's lyrics are virtualized,
    // so the phone builds only the rows on screen instead of every wrapped Text at once.
    ListView {
        id: flick
        anchors.fill: parent
        clip: true
        visible: view.showLines
        model: view.lyrics.lines
        spacing: 14
        cacheBuffer: 600
        flickableDirection: Flickable.VerticalFlick
        boundsBehavior: Flickable.DragOverBounds

        // Room for the first line to sit a third of the way down.
        header: Item { width: flick.width; height: view.synced ? flick.height / 3 - flick.spacing : 0 }

        onMovementStarted: {
            scroll.stop();
            view.browsing = true;
            resume.stop();
        }
        onMovementEnded: resume.restart()

        NumberAnimation {
            id: scroll
            target: flick
            property: "contentY"
            duration: view.store.liteMode ? 0 : view.settleMs
            // LYRIC_EASING: away quickly, in slowly and softly.
            easing.type: Easing.OutQuart
        }

        delegate: Item {
                    id: row
                    property bool gap: !!modelData.gap
                    property bool current: view.synced && index === view.lyrics.index
                    property bool rightSide: view.lyrics.duet && !!modelData.right
                    width: flick.width
                    height: gap ? 28 : text.paintedHeight + 4 + (backing.visible ? backing.paintedHeight + 2 : 0)
                    // An empty plain-lyrics line is a verse break.
                    visible: gap ? view.synced : true

                    Text {
                        id: text
                        visible: !row.gap
                        x: row.rightSide ? parent.width - width : 0
                        width: parent.width * (view.lyrics.duet ? view.duetWidth : 1)
                        horizontalAlignment: row.rightSide ? Text.AlignRight : Text.AlignLeft
                        wrapMode: Text.WordWrap
                        color: "#ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: Math.round((view.synced ? 24 : 20) * (view.store ? view.store.lyricsScale : 1))
                        font.bold: view.synced
                        text: row.gap ? "" : modelData.x
                        transformOrigin: row.rightSide ? Item.Right : Item.Left
                        opacity: view.alphaFor(index)
                        scale: tap.pressed ? view.pressedScale : row.current || !view.synced ? 1 : view.inactiveScale

                        Behavior on opacity { enabled: !view.store.liteMode; NumberAnimation { duration: view.settleMs } }
                        Behavior on scale { enabled: !view.store.liteMode; NumberAnimation { duration: 160 } }
                    }

                    Text {
                        id: backing
                        visible: !row.gap && !!modelData.bg
                        x: text.x
                        y: text.paintedHeight + 2
                        width: text.width
                        horizontalAlignment: text.horizontalAlignment
                        wrapMode: Text.WordWrap
                        color: "#ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: Math.round(text.font.pixelSize * view.backingScale)
                        opacity: text.opacity * view.backingAlpha
                        text: visible ? modelData.bg : ""
                    }

                    // An instrumental break, counted out by three dots.
                    Row {
                        visible: row.gap
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 5
                        transformOrigin: Item.Left
                        scale: row.current ? 1 : view.gapRestScale
                        opacity: row.current ? 1 : view.alphaFor(index)

                        Behavior on scale { enabled: !view.store.liteMode; NumberAnimation { duration: view.settleMs } }

                        Repeater {
                            model: 3
                            Rectangle {
                                width: 13
                                height: 13
                                radius: 6.5
                                color: "#ffffff"
                                // Dot i lights over the i-th third of the break.
                                opacity: row.current
                                         ? view.gapDotRest + (1 - view.gapDotRest)
                                           * Math.max(0, Math.min(1, view.lyrics.gapFill * 3 - index))
                                         : view.gapDotRest
                            }
                        }
                    }

                    MouseArea {
                        id: tap
                        anchors.fill: parent
                        enabled: view.synced
                        onClicked: {
                            var ms = view.lyrics.seekTarget(index);
                            if (ms < 0)
                                return;
                            Haptic.play("tap");
                            view.browsing = false;
                            resume.stop();
                            view.store.command("seek", {ms: ms});
                        }
                    }
        }

        // Where they came from, and the timing nudge (BitChord's
        // LyricsOffsetSheet, as two buttons), plus room for the last line to reach the mark.
        footer: Item {
                width: flick.width
                height: 64 + (view.synced ? flick.height * 2 / 3 - 64 : 0)

                Text {
                    id: credit
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    color: platformStyle.colorNormalMid
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall - 2
                    text: (view.lyrics.source !== "" ? "Lyrics from " + Util.lyricsSource(view.lyrics.source) : "Lyrics")
                          + (!view.synced ? "\nNot synced to the song"
                             : view.lyrics.offsetMs === 0 ? ""
                             : "\nWords " + Math.abs(view.lyrics.offsetMs / 1000).toFixed(2) + " s "
                               + (view.lyrics.offsetMs > 0 ? "later" : "earlier") + " (hold to reset)")
                }

                Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 4
                    visible: view.synced

                    Repeater {
                        model: [{label: "−", step: -250}, {label: "+", step: 250}]
                        Rectangle {
                            width: 44
                            height: 36
                            radius: 18
                            color: nudge.pressed ? "#55ffffff" : "#22ffffff"
                            Text {
                                anchors.centerIn: parent
                                color: "#ffffff"
                                font.pixelSize: 22
                                text: modelData.label
                            }
                            MouseArea {
                                id: nudge
                                anchors.fill: parent
                                onClicked: {
                                    Haptic.play("tick");
                                    view.lyrics.setOffset(view.lyrics.offsetMs + modelData.step);
                                }
                                onPressAndHold: view.lyrics.setOffset(0)
                            }
                        }
                    }
                }
        }
    }

    // Back to following the song a while after the finger lets go.
    Timer {
        id: resume
        interval: 3000
        onTriggered: {
            view.browsing = false;
            view.follow(true);
        }
    }

    // Loading, nothing found, or a song without words.
    Column {
        anchors.centerIn: parent
        width: parent.width - 32
        spacing: 10
        visible: !view.showLines

        Image {
            anchors.horizontalCenter: parent.horizontalCenter
            source: "../images/note.png"
            visible: view.lyrics.status === "instrumental"
        }

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
            text: {
                var s = view.lyrics.status;
                if (s === "loading")
                    return "Looking for lyrics…";
                if (s === "instrumental")
                    return "Instrumental";
                if (s === "error")
                    return "Couldn't get the lyrics.\nTap to try again.";
                if (view.lyrics.trackId === "")
                    return "No lyrics for this";
                return "No lyrics for this song";
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        visible: !view.showLines
        onClicked: {
            if (view.lyrics.status === "error")
                view.lyrics.retry();
            else
                view.backgroundClicked();
        }
    }
}
