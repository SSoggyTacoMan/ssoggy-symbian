import QtQuick 2.15
Rectangle {
    id: busy
    property bool running: false
    property bool platformInverted: false
    width: 40; height: 40; radius: width / 2; color: "transparent"; border.width: 4; border.color: platformInverted ? "#444" : "#9AC2F0"
    Rectangle { width: 8; height: 8; radius: 4; color: "#3B78C4"; x: parent.width / 2 - 4; y: -2 }
    RotationAnimation on rotation { running: busy.running && busy.visible; from: 0; to: 360; duration: 900; loops: Animation.Infinite }
}
