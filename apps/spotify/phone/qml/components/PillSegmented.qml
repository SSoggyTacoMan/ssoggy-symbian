// A row of choices in a rounded track, with a pill that slides under the
// chosen one. From BitChord (GPL-3.0) `PillSegmentedControl.kt`, flat fills
// only (no blur or shadow on the N8); see NOTICE.md.
//
//   PillSegmented { model: ["Playlists", "Albums", "Artists"]; onSelected: ... }
import QtQuick 1.1
import "../js/haptic.js" as Haptic

Item {
    id: pill
    property variant model: []
    property int currentIndex: 0
    property int count: model.length ? model.length : 0
    property real segment: count > 0 ? (width - 2 * inset) / count : 0
    property int inset: 3
    // On a page that stays dark in the light theme (Replay).
    property bool onDark: false
    property bool light: skin.light && !onDark

    // Only when a finger picks a choice, not when currentIndex is set.
    signal selected(int index)

    height: 40

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: pill.light ? skin.chip : "#22ffffff"
    }

    Rectangle {
        id: thumb
        x: pill.inset + pill.currentIndex * pill.segment
        y: pill.inset
        width: pill.segment
        height: pill.height - 2 * pill.inset
        radius: height / 2
        color: pill.light ? "#121212" : "#ffffff"
        visible: pill.count > 0
        Behavior on x { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    }

    Row {
        x: pill.inset
        y: pill.inset

        Repeater {
            model: pill.model
            delegate: Item {
                width: pill.segment
                height: pill.height - 2 * pill.inset

                Text {
                    anchors.centerIn: parent
                    width: parent.width - 8
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    color: index === pill.currentIndex ? (pill.light ? "#ffffff" : "#000000")
                           : pill.light ? skin.text : platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                    font.bold: index === pill.currentIndex
                    text: modelData
                }

                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        if (index === pill.currentIndex)
                            return;
                        Haptic.play("select");
                        pill.currentIndex = index;
                        pill.selected(index);
                    }
                }
            }
        }
    }
}
