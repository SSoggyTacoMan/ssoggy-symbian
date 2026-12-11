// A page's action row: a white Play pill with round Shuffle and Save
// buttons either side. From BitChord (GPL-3.0) `DetailScreen.kt` (the
// release page's action row: "Shuffle and Add to Library either side of
// the Play pill"); see NOTICE.md. Flat fills only.
import QtQuick 1.1
import "../js/haptic.js" as Haptic

Item {
    id: actions
    // This page's music is the one playing: the pill pauses it.
    property bool playing: false
    property bool showSave: true
    property bool showShuffle: true
    property bool saved: false

    signal playClicked()
    signal shuffleClicked()
    signal saveClicked()

    height: 52

    Rectangle {
        id: pill
        anchors.centerIn: parent
        width: Math.min(176, actions.width * 0.46)
        height: 46
        radius: height / 2
        // White on dark; green on light, where white would vanish.
        color: skin.light ? (pillMouse.pressed ? "#18a34a" : "#1db954")
                          : (pillMouse.pressed ? "#d0ffffff" : "#ffffff")
        scale: pillMouse.pressed ? 0.95 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }

        Row {
            anchors.centerIn: parent
            spacing: 8

            Image {
                anchors.verticalCenter: parent.verticalCenter
                smooth: true
                source: actions.playing ? "../images/pause_dark.png" : "../images/play_dark.png"
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                color: "#000000"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
                font.bold: true
                text: actions.playing ? "Pause" : "Play"
            }
        }

        MouseArea {
            id: pillMouse
            anchors.fill: parent
            anchors.margins: -4
            onClicked: {
                Haptic.play(actions.playing ? "pause" : "resume");
                actions.playClicked();
            }
        }
    }

    Rectangle {
        anchors.right: pill.left
        anchors.rightMargin: 18
        anchors.verticalCenter: parent.verticalCenter
        width: 46
        height: 46
        radius: 23
        color: skin.chip
        visible: actions.showShuffle

        IconButton {
            anchors.fill: parent
            source: skin.icon("shuffle")
            onClicked: actions.shuffleClicked()
        }
    }

    Rectangle {
        anchors.left: pill.right
        anchors.leftMargin: 18
        anchors.verticalCenter: parent.verticalCenter
        width: 46
        height: 46
        radius: 23
        color: skin.chip
        visible: actions.showSave

        IconButton {
            anchors.fill: parent
            source: actions.saved ? "../images/added.png" : skin.icon("add")
            haptic: actions.saved ? "toggleOff" : "toggleOn"
            onClicked: actions.saveClicked()
        }
    }
}
