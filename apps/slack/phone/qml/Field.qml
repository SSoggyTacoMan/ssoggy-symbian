// A labelled text box in Slack's onboarding style: label above, rounded dark box, a hint
// or error line below. A bare TextInput so the platform frame doesn't double the border.
import QtQuick 1.1
import "js/theme.js" as T

Column {
    id: f
    property alias text: input.text
    property alias input: input
    property string label: ""
    property string placeholder: ""
    property string hint: ""
    property bool error: false
    property bool secret: false
    property int hints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
    signal accepted

    width: parent ? parent.width : 300
    spacing: 6

    function focusNow() { input.forceActiveFocus(); input.openSoftwareInputPanel(); }

    Text {
        visible: f.label !== ""
        textFormat: Text.PlainText
        text: f.label
        color: T.textBright
        font.pixelSize: T.fontSmall
        font.bold: true
    }
    Rectangle {
        width: parent.width
        height: 50
        radius: 8
        smooth: true
        color: T.container
        border.width: input.activeFocus || f.error ? 2 : 1
        border.color: f.error ? T.red : (input.activeFocus ? T.blue : T.lineStrong)
        TextInput {
            id: input
            anchors.left: parent.left; anchors.leftMargin: 14
            anchors.right: parent.right; anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            color: T.textBright
            selectionColor: T.blue
            font.pixelSize: T.fontSmall + 1
            echoMode: f.secret ? TextInput.PasswordEchoOnEdit : TextInput.Normal
            inputMethodHints: f.hints
            Keys.onReturnPressed: f.accepted()
            Keys.onEnterPressed: f.accepted()
        }
        Text {
            anchors.left: input.left; anchors.right: input.right
            anchors.verticalCenter: parent.verticalCenter
            visible: input.text === "" && !input.activeFocus
            textFormat: Text.PlainText
            text: f.placeholder
            elide: Text.ElideRight
            color: T.text3
            font.pixelSize: T.fontSmall + 1
        }
        MouseArea { anchors.fill: parent; z: -1; onClicked: f.focusNow() }
    }
    Text {
        visible: f.hint !== ""
        width: parent.width
        textFormat: Text.PlainText
        text: f.hint
        wrapMode: Text.Wrap
        color: f.error ? T.red : T.text2
        font.pixelSize: T.fontTiny
    }
}
