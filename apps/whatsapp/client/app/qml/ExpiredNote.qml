import QtQuick 1.1
import com.nokia.symbian 1.1

// What to say where a picture from the relay did not load. QML's Image never says why, so this asks the
// relay once more; it stays empty and hidden unless the answer is "expired" (410).
Text {
    id: note
    property string msgId: ""
    property int w: 320
    property bool failed: false
    property string reason: ""

    function ask() {
        reason = "";
        if (failed)
            app.whyNoPicture(msgId, w, function (text) { reason = text; });
    }
    onFailedChanged: ask()
    Component.onCompleted: ask()

    visible: reason !== ""
    text: reason
    wrapMode: Text.Wrap
    horizontalAlignment: Text.AlignHCenter
    color: platformStyle.colorNormalMid
    font.family: platformStyle.fontFamilyRegular
    font.pixelSize: platformStyle.fontSizeSmall
}
