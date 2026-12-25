// Asks for one line of text. Belle's own dialogs can't hold a text field that opens the keyboard well.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/strings.js" as S
import "../js/theme.js" as T

Rectangle {
    id: p
    property string title: ""
    property string placeholder: ""
    property string okText: S.save
    property bool allowEmpty: false
    property alias text: input.text
    signal accepted(string text)

    function ask(heading, hint, value, ok) {
        title = heading;
        placeholder = hint;
        okText = ok;
        input.text = value;
        visible = true;
        input.forceActiveFocus();
    }
    function close() {
        visible = false;
        input.focus = false;
    }

    anchors.fill: parent
    visible: false
    color: "#CC000000"
    z: 50
    MouseArea { anchors.fill: parent; onClicked: p.close() }

    Rectangle {
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: T.pad; topMargin: 40 }
        height: box.height + 2 * T.pad
        radius: 6
        color: T.bar
        MouseArea { anchors.fill: parent }      // a tap beside the field doesn't close it
        Column {
            id: box
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: T.pad }
            spacing: T.pad
            PlainText { width: parent.width; text: p.title; font.bold: true }
            TextField {
                id: input
                width: parent.width
                placeholderText: p.placeholder
                inputMethodHints: p.allowEmpty ? Qt.ImhNone : Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhUrlCharactersOnly
            }
            Row {
                width: parent.width
                spacing: T.pad
                PushButton { width: (parent.width - T.pad) / 2; quiet: true; text: S.cancel; onClicked: p.close() }
                PushButton {
                    width: (parent.width - T.pad) / 2
                    text: p.okText
                    enabled: p.allowEmpty || input.text !== ""
                    onClicked: { var value = input.text; p.close(); p.accepted(value); }
                }
            }
        }
    }
}
