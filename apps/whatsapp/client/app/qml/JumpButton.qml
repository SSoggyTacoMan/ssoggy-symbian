import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Store.js" as Store

// Scrolled up: a round button back to the newest message, with how many came in meanwhile.
// Part of ChatPage.qml: uses its ids (page, msgs, list, header, contextBar, ...).
Item {
    id: jumpButton
    property alias countText: newCount.text  // for the UI harness
    function click() { jumpMouse.clicked(null); }

    width: 46
    height: 46
    property bool shown: !page.atBottom && !page.newerMissing && msgs.count > 0
    opacity: shown ? 1 : 0
    visible: opacity > 0
    scale: shown ? 1 : 0.6
    Behavior on opacity { enabled: !Store.liteMode();  NumberAnimation { duration: 150 } }
    Behavior on scale { enabled: !Store.liteMode();  NumberAnimation { duration: 180; easing.type: Easing.OutBack } }

    Rectangle {
        anchors.fill: parent
        radius: 23
        smooth: true
        color: "#2A2F32"
        border.color: Qt.rgba(1, 1, 1, 0.15)
        scale: jumpMouse.pressed ? 0.9 : 1
        Item {  // a down chevron from two bars
            anchors.centerIn: parent
            anchors.verticalCenterOffset: 2
            width: 20
            height: 12
            Rectangle { x: 0; y: 2; width: 13; height: 3; radius: 1; smooth: true; color: "white"; rotation: 40 }
            Rectangle { x: 8; y: 2; width: 13; height: 3; radius: 1; smooth: true; color: "white"; rotation: -40 }
        }
    }
    Rectangle {  // new-message count
        visible: page.newBelow > 0
        anchors { right: parent.right; top: parent.top; rightMargin: -4; topMargin: -4 }
        height: 20
        width: Math.max(20, newCount.paintedWidth + 10)
        radius: 10
        smooth: true
        color: app.green
        Text {
            id: newCount
            anchors.centerIn: parent
            text: page.newBelow > 99 ? "99+" : page.newBelow
            color: "white"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: 12
            font.bold: true
        }
    }
    MouseArea {
        id: jumpMouse
        anchors.fill: parent
        anchors.margins: -8
        onClicked: { page.newBelow = 0; page.scrollToEnd(); }
    }
}
