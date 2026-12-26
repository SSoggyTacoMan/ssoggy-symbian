import QtQuick 1.1

// One line of plain text (nothing the relay sends is read as markup), cut off with dots when it doesn't fit.
// It may not limit its lines: a Text that does is never cut off in Qt 4. More lines: Par.
Text {
    textFormat: Text.PlainText
    color: ui.text
    font.pixelSize: ui.body
    elide: Text.ElideRight
}
