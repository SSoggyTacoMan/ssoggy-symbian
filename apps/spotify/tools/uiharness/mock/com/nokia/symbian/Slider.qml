import QtQuick 2.15
// Slider: a track and a handle; value snaps to stepSize.
Item {
    id: s
    property real minimumValue: 0
    property real maximumValue: 1
    property real stepSize: 0
    property real value: 0
    property bool pressed: area.pressed
    property bool valueIndicatorVisible: false
    property string valueIndicatorText: ""
    property bool platformInverted: false
    property int orientation: Qt.Horizontal
    property bool inverted: false
    implicitHeight: 40
    height: 40
    function frac() { var span = maximumValue - minimumValue; return span > 0 ? (value - minimumValue) / span : 0 }
    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: parent.width; height: 6; radius: 3; color: "#555"
        Rectangle { width: parent.width * s.frac(); height: parent.height; radius: 3; color: "#1DB954" } }
    Rectangle { width: 24; height: 24; radius: 12; color: "white"; anchors.verticalCenter: parent.verticalCenter; x: (s.width - 24) * s.frac() }
    MouseArea { id: area; anchors.fill: parent
        function setFrom(mx) { var f = Math.max(0, Math.min(1, mx / s.width)); var v = s.minimumValue + f * (s.maximumValue - s.minimumValue);
            if (s.stepSize > 0) v = Math.round(v / s.stepSize) * s.stepSize; s.value = v }
        onPressed: setFrom(mouse.x); onPositionChanged: setFrom(mouse.x) }
}
