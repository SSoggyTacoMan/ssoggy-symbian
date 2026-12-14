// D9: Diagnostics — the last 50 connection events (timestamp + status/code only; never
// tokens, keys or message text), with a Copy button to paste into an issue.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    objectName: "diagnostics"
    orientationLock: PageOrientation.LockPortrait

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
        ToolButton {
            iconSource: "toolbar-share"
            onClicked: {
                var lines = ["Symbiscord diagnostics " + new Date().toISOString()];
                var log = page.client ? page.client.connLog : [];
                for (var i = log.length - 1; i >= 0; i--) {
                    var e = log[i];
                    lines.push(U.clock(e.t) + " " + new Date(e.t * 1000).toDateString()
                               + " status=" + e.status + (e.code !== "" ? " " + e.code : ""));
                }
                if (lines.length === 1) lines.push("(no connection events yet)");
                page.app.copy(lines.join("\n"));
            }
        }
    }

    Rectangle { anchors.fill: parent; color: T.bgChat }

    PageHeader {
        id: header
        title: "Diagnostics"
        client: page.client
    }

    ListView {
        id: list
        anchors.top: header.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        clip: true
        cacheBuffer: 400
        model: page.client ? page.client.connLog.length : 0
        delegate: ListItem {
            width: list.width
            ListItemText {
                anchors.left: parent.paddingItem.left
                role: "Title"
                width: parent.width
                text: {
                    var e = page.client.connLog[index];
                    var d = new Date(e.t * 1000);
                    return d.toDateString() + " " + U.clock(e.t)
                           + "  status " + e.status + (e.code !== "" ? "  " + e.code : "");
                }
            }
        }
        onModelChanged: positionViewAtBeginning()
    }
    ScrollDecorator { flickableItem: list }

    Text {
        anchors.centerIn: parent
        visible: list.count === 0
        textFormat: Text.PlainText
        text: "No connection events yet."
        color: platformStyle.colorNormalMid
        font.pixelSize: T.fontNormal
    }
}
