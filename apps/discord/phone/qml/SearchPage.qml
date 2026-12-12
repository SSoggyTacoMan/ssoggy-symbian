// Message search (quality plan D6): a query box plus results, newest first.
// Channel-scoped when opened from a chat's menu, guild-wide when opened with a guild.
// Tapping a result opens that chat and jumps to the message.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    property string channelId: ""
    property string guildId: ""
    objectName: "search"
    orientationLock: PageOrientation.LockPortrait

    property string query: ""
    property bool loading: false
    property string error: ""
    property variant results: []
    property int total: 0
    property variant next: null

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
    }

    Rectangle { anchors.fill: parent; color: T.bgChat }

    PageHeader {
        id: header
        title: page.channelId !== "" ? "Search in " + page.client.currentChannelPrefix + page.client.currentChannelName
                                    : "Search the server"
        client: page.client
    }

    Column {
        id: form
        anchors.top: header.bottom
        width: parent.width
        spacing: 6
        Row {
            x: T.pad; width: parent.width - 2 * T.pad
            spacing: 8
            TextField {
                id: field
                width: parent.width - sendBtn.width - 8
                placeholderText: "Search messages…"
                Keys.onReturnPressed: page.runSearch()
                Keys.onEnterPressed: page.runSearch()
            }
            Button {
                id: sendBtn
                text: "Search"
                enabled: field.text.replace(/^\s+|\s+$/g, "") !== "" && !page.loading
                onClicked: page.runSearch()
            }
        }
        Text {
            x: T.pad
            visible: page.error !== ""
            textFormat: Text.PlainText
            width: parent.width - 2 * T.pad
            wrapMode: Text.Wrap
            color: page.error === "rate_limited" ? "#fee75c" : "#ed4245"
            font.pixelSize: T.fontSmall
            text: page.error === "rate_limited"
                  ? "Searching too fast — Discord wants a 2 s pause. Try again in a moment."
                  : "Search failed. Check the connection and try again."
        }
    }

    ListView {
        id: list
        anchors.top: form.bottom
        anchors.topMargin: 6
        anchors.bottom: parent.bottom
        width: parent.width
        clip: true
        cacheBuffer: 400
        model: page.results
        delegate: ListItem {
            width: list.width
            onClicked: {
                // results are full message views: channel + id open the chat at that message
                page.app.openChat(modelData.channel, modelData.id)
            }
            Column {
                anchors.left: parent.paddingItem.left
                anchors.right: parent.paddingItem.right
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 2 * T.pad
                spacing: 2
                Row {
                    spacing: 6
                    Text {
                        textFormat: Text.PlainText
                        text: modelData.author ? modelData.author.name : "?"
                        color: modelData.author && modelData.author.color ? modelData.author.color : platformStyle.colorNormalLight
                        font.pixelSize: T.fontSmall; font.bold: true
                    }
                    Text {
                        textFormat: Text.PlainText
                        text: U.clock(modelData.ts) + (page.channelId === "" && page.client
                               ? " · " + page.client.channelName(modelData.channel) : "")
                        color: platformStyle.colorNormalDark
                        font.pixelSize: T.fontTiny
                    }
                }
                Text {
                    textFormat: Text.PlainText
                    width: parent.width
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    wrapMode: Text.Wrap
                    text: modelData.text || "[attachment]"
                    color: platformStyle.colorNormalLight
                    font.pixelSize: T.fontSmall
                }
            }
        }
    }
    ScrollDecorator { flickableItem: list }

    BusyIndicator {
        anchors.centerIn: parent
        visible: page.loading
        running: visible
    }

    Text {
        anchors.centerIn: parent
        visible: !page.loading && page.query !== "" && page.results.length === 0 && page.error === ""
        textFormat: Text.PlainText
        text: "No messages match “" + page.query + "”."
        color: platformStyle.colorNormalMid
        font.pixelSize: T.fontNormal
    }

    function runSearch() {
        var q = field.text.replace(/^\s+|\s+$/g, "");
        if (!q || !page.client) return;
        page.query = q;
        page.loading = true;
        page.error = "";
        page.results = [];
        page.next = null;
        page.client.search(q, page.channelId, page.guildId, 0, function (err, d) {
            page.loading = false;
            if (err) { page.error = err; return; }
            page.results = d.messages || [];
            page.total = d.total || 0;
            page.next = d.next;
        });
    }
}
