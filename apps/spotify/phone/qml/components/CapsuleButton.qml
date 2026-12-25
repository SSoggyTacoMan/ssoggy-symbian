// A white pill with dark words, for the welcome and pairing screens. After
// BitChord's OnboardingScreen.kt (GPL-3.0, see NOTICE.md). Flat fills only.
import QtQuick 1.1
import "../js/haptic.js" as Haptic

Rectangle {
    id: button
    property string text: ""
    // The quieter kind: an outline, for what most people won't need.
    property bool quiet: false
    signal clicked()

    height: 52
    radius: height / 2
    color: quiet ? (mouse.pressed ? "#40ffffff" : "#1affffff") : (mouse.pressed ? "#d0ffffff" : "#ffffff")
    opacity: enabled ? 1 : 0.4

    Text {
        anchors.centerIn: parent
        width: parent.width - 2 * platformStyle.paddingLarge
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
        color: button.quiet ? "#ffffff" : "#000000"
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeMedium
        font.bold: true
        textFormat: Text.PlainText
        text: button.text
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        enabled: button.enabled
        onClicked: {
            Haptic.play("tap");
            button.clicked();
        }
    }
}
