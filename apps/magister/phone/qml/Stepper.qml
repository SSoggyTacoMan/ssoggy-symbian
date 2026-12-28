import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/format.js" as Format

// A number to change with a thumb: buttons for a step up or down, or type it.
Item {
    id: stepper
    property string label: ""
    property alias text: field.text
    property real step: 0.1
    property real low: 1
    property real high: 10
    signal edited
    width: parent ? parent.width : 300
    height: 54

    function bump(by) {
        var v = Format.parseNumber(field.text);
        if (isNaN(v)) v = low;
        v = Math.max(low, Math.min(high, Math.round((v + by) * 10) / 10));
        field.text = v.toFixed(1).replace(".", ",");
    }

    Par {
        width: parent.width - 170
        anchors.verticalCenter: parent.verticalCenter
        lines: 2
        text: stepper.label
        color: ui.sub
        font.pixelSize: ui.small
    }
    IconButton { x: parent.width - 164; anchors.verticalCenter: parent.verticalCenter; icon: "minus"; onClicked: stepper.bump(-stepper.step) }
    TextField {
        id: field
        x: parent.width - 120
        width: 72
        anchors.verticalCenter: parent.verticalCenter
        platformInverted: ui.light
        inputMethodHints: Qt.ImhFormattedNumbersOnly
        maximumLength: 4
        onTextChanged: stepper.edited()
    }
    IconButton { x: parent.width - 44; anchors.verticalCenter: parent.verticalCenter; icon: "plus"; onClicked: stepper.bump(stepper.step) }
}
