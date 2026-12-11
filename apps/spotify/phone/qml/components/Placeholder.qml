// Loading (grey song-row skeletons), error with "Try again", or an
// empty-list message.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/motion.js" as Motion

Item {
    id: root
    property bool loading: false
    property string error: ""
    property string emptyText: ""
    property bool empty: false
    // Rows of skeleton while loading; 0 shows the spinner instead.
    property int skeletonRows: 6
    // On a page that stays dark in the light theme (Replay).
    property bool onDark: false
    property bool light: skin.light && !onDark
    signal retry()

    property bool skeleton: loading && skeletonRows > 0
    // Lite mode: the grey rows stay still instead of pulsing (read once, at creation).
    property bool lite: Motion.lite

    width: parent ? parent.width : 360
    height: skeleton ? skeletons.height
            : loading || error !== "" || (empty && emptyText !== "") ? Math.max(column.height + 48, 96) : 0
    visible: height > 0

    BusyIndicator {
        platformInverted: skin.light && !root.onDark
        anchors.centerIn: parent
        width: 48
        height: 48
        running: root.loading && !root.skeleton
        visible: root.loading && !root.skeleton
    }

    // Stand-ins for song rows, down to the 52 px cover (BitChord's
    // SongRowSkeleton). One slow pulse on the whole group rather than a
    // shimmer sweeping each row: that would repaint every row every frame.
    Column {
        id: skeletons
        width: parent.width
        visible: root.skeleton

        // BitChord's TitleWidths and SubtitleWidths.
        property variant titleWidths: [0.68, 0.46, 0.58, 0.74, 0.52]
        property variant subtitleWidths: [0.34, 0.44, 0.27, 0.38, 0.31]

        SequentialAnimation on opacity {
            running: root.skeleton && root.visible && !root.lite
            loops: Animation.Infinite
            NumberAnimation { from: 1; to: 0.5; duration: 700; easing.type: Easing.InOutSine }
            NumberAnimation { from: 0.5; to: 1; duration: 700; easing.type: Easing.InOutSine }
        }

        Repeater {
            model: root.skeleton ? root.skeletonRows : 0

            Item {
                width: skeletons.width
                height: 68

                Rectangle {
                    id: block
                    x: platformStyle.paddingLarge
                    width: 52
                    height: 52
                    radius: 4
                    anchors.verticalCenter: parent.verticalCenter
                    color: root.light ? skin.skeleton : "#2a2a2a"
                }

                Column {
                    x: block.x + block.width + platformStyle.paddingLarge
                    width: parent.width - x - platformStyle.paddingLarge
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 7

                    Rectangle {
                        width: parent.width * skeletons.titleWidths[index % 5]
                        height: 14
                        radius: 4
                        color: root.light ? skin.skeleton : "#2a2a2a"
                    }

                    Rectangle {
                        width: parent.width * skeletons.subtitleWidths[index % 5]
                        height: 11
                        radius: 4
                        color: root.light ? skin.skeletonDim : "#222222"
                    }
                }
            }
        }
    }

    Column {
        id: column
        anchors.centerIn: parent
        width: parent.width - 2 * platformStyle.paddingLarge
        spacing: platformStyle.paddingLarge
        visible: !root.loading

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: root.light ? skin.textDim : platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
            text: root.error !== "" ? root.error : root.emptyText
        }

        Button {
            platformInverted: skin.light && !root.onDark
            anchors.horizontalCenter: parent.horizontalCenter
            visible: root.error !== ""
            text: "Try again"
            onClicked: root.retry()
        }
    }
}
