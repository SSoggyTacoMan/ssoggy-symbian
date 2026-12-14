import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Store.js" as Store

// A quiet "nothing here" screen: a drawn icon, a title and a hint.
// Icons are built from shapes: the phone's font can't be trusted with symbols.
Column {
    id: root
    property string icon: "chat"        // chat | done | search | wait
    property string title: ""
    property string hint: ""
    spacing: platformStyle.paddingMedium
    opacity: visible ? 1 : 0
    Behavior on opacity { enabled: !Store.liteMode();  NumberAnimation { duration: 200 } }

    Item {
        anchors.horizontalCenter: parent.horizontalCenter
        width: 84
        height: 84

        Rectangle {  // soft disc behind every icon
            anchors.fill: parent
            radius: 42
            smooth: true
            color: root.icon === "done" ? Qt.rgba(37 / 255, 211 / 255, 102 / 255, 0.18) : Qt.rgba(1, 1, 1, 0.07)
        }

        Item {  // chat: a speech bubble with three dots
            anchors.centerIn: parent
            width: 44
            height: 36
            visible: root.icon === "chat"
            Rectangle { width: 44; height: 30; radius: 10; smooth: true; color: "#8696A0" }
            Rectangle { x: 8; y: 22; width: 12; height: 12; rotation: 45; smooth: true; color: "#8696A0" }
            Row {
                x: 9; y: 12
                spacing: 5
                Repeater {
                    model: 3
                    Rectangle { width: 6; height: 6; radius: 3; smooth: true; color: "#1E2428" }
                }
            }
        }

        Item {  // done: a green tick
            anchors.centerIn: parent
            width: 44
            height: 44
            visible: root.icon === "done"
            Rectangle { x: 4; y: 23; width: 18; height: 7; radius: 3; smooth: true; color: app.green; rotation: 45 }
            Rectangle { x: 13; y: 17; width: 32; height: 7; radius: 3; smooth: true; color: app.green; rotation: -50 }
        }

        Item {  // search: a magnifying glass
            anchors.centerIn: parent
            width: 44
            height: 44
            visible: root.icon === "search"
            Rectangle { x: 4; y: 4; width: 26; height: 26; radius: 13; smooth: true; color: "transparent"; border.width: 5; border.color: "#8696A0" }
            Rectangle { x: 25; y: 31; width: 17; height: 6; radius: 3; smooth: true; color: "#8696A0"; rotation: 45 }
        }

        BusyIndicator {  // wait: still connecting
            anchors.centerIn: parent
            width: 44
            height: 44
            running: root.icon === "wait" && root.visible
            visible: root.icon === "wait"
        }
    }

    Text {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: root.title
        color: platformStyle.colorNormalLight
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeLarge
        font.bold: true
    }
    Text {
        width: parent.width
        visible: root.hint !== ""
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: root.hint
        color: platformStyle.colorNormalMid
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
    }
}
