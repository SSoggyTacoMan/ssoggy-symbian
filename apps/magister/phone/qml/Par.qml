import QtQuick 1.1

// Plain text over as many lines as it needs, or at most `lines`.
Text {
    property int lines: 0
    textFormat: Text.PlainText
    color: ui.text
    font.pixelSize: ui.body
    wrapMode: Text.Wrap
    // without a limit nothing may elide: Qt 4 would stop after the first line
    elide: lines > 0 ? Text.ElideRight : Text.ElideNone
    maximumLineCount: lines > 0 ? lines : 100000
}
