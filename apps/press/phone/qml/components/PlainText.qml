// Plain text in the app's style. Remote text must never be read as markup.
import QtQuick 1.1
import "../js/theme.js" as T

Text {
    textFormat: Text.PlainText
    color: T.text
    font.pixelSize: T.normal
    // Only single lines elide: on the phone, eliding a wrapped text cuts it to one line.
    elide: wrapMode === Text.NoWrap ? Text.ElideRight : Text.ElideNone
}
