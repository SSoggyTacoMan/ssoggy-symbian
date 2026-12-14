// "Add reaction": a search pill, a row of category tabs (frequently used first, the
// workspace's custom emoji last), and a grid that scrolls inside a fixed height so the sheet
// doesn't jump between tabs. The relay draws each emoji as a PNG (Symbian fonts have none).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/emojis.js" as E

Sheet {
    lite: client ? client.liteMode : false
    id: picker
    property variant client
    property string cid: ""
    property string mid: ""
    signal picked(string key)
    title: "Add reaction"

    property string tab: "top"
    property alias filter: filterInput.text
    property variant custom: client ? client.customEmoji : []
    // Tabs: [{key, label, icon}], icons are emoji names.
    property variant tabs: tabList(custom)
    property variant names: filter !== ""
        ? E.match(filter.replace(/[: ]/g, "").toLowerCase(), client ? client.topEmoji : [], 70, custom)
        : namesFor(tab)
    property string heading
    heading: {
        if (filter !== "") return names.length > 0 ? "Search results" : "";
        for (var i = 0; i < tabs.length; i++) if (tabs[i].key === tab) return tabs[i].label;
        return "";
    }

    function tabList(customEmoji) {
        var t = [];
        t.push({ key: "top", label: "Frequently used", icon: "" });
        for (var i = 0; i < E.CATEGORIES.length; i++) t.push(E.CATEGORIES[i]);
        if (customEmoji.length > 0) t.push({ key: "custom", label: "Custom", icon: customEmoji[0] });
        return t;
    }

    function namesFor(key) {
        if (key === "top") {
            var top = client ? client.topEmoji.slice(0) : [];
            var seen = {}, out = [];
            for (var i = 0; i < top.length; i++) { seen[top[i]] = true; out.push(top[i]); }
            for (var j = 0; j < E.COMMON.length && out.length < 35; j++)
                if (!seen[E.COMMON[j]]) out.push(E.COMMON[j]);
            return out;
        }
        if (key === "custom") return custom;
        for (var k = 0; k < E.CATEGORIES.length; k++)
            if (E.CATEGORIES[k].key === key) return E.CATEGORIES[k].names;
        return [];
    }

    function openFor(cid_, mid_) {
        cid = cid_;
        mid = mid_;
        filterInput.text = "";
        tab = "top";
        if (client) client.loadCustomEmoji();
        open();
    }
    onTabChanged: grid.contentY = 0
    onFilterChanged: grid.contentY = 0

    // Search pill: type "thu" for thumbsup-like names; clears each time the sheet opens.
    Rectangle {
        x: T.pad; width: parent.width - 2 * T.pad
        height: 40; radius: 20
        smooth: true
        color: T.bg
        border.width: 1
        border.color: filterInput.activeFocus ? T.focusLine : T.lineStrong
        Image { x: 12; anchors.verticalCenter: parent.verticalCenter; width: 20; height: 20
                sourceSize.width: 20; sourceSize.height: 20; source: "images/search-dim.png" }
        TextInput {
            id: filterInput
            anchors.left: parent.left; anchors.leftMargin: 40
            anchors.right: parent.right; anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            color: T.textBright
            font.pixelSize: T.fontSmall
            inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
        }
        Text {
            anchors.fill: filterInput
            visible: filterInput.text === ""
            textFormat: Text.PlainText
            text: "Search all emoji"
            color: T.text3
            font.pixelSize: T.fontSmall
            verticalAlignment: Text.AlignVCenter
        }
        MouseArea { anchors.fill: parent; z: -1
                    onClicked: { filterInput.forceActiveFocus(); filterInput.openSoftwareInputPanel(); } }
    }
    Item { width: 1; height: 6 }

    // Category tabs: one emoji each, the open one underlined. Hidden while searching.
    Flickable {
        width: parent.width
        height: picker.filter === "" ? 44 : 0
        visible: height > 0
        contentWidth: tabRow.width + 2 * (T.pad - 6)
        contentHeight: height
        flickableDirection: Flickable.HorizontalFlick
        clip: true
        Row {
            id: tabRow
            x: T.pad - 6
            Repeater {
                model: picker.tabs
                Item {
                    width: 40; height: 44
                    property bool on: picker.tab === modelData.key
                    Rectangle { anchors.fill: parent; anchors.margins: 2; radius: 8
                                color: tabMouse.pressed ? T.pressed : "transparent" }
                    Image {
                        anchors.centerIn: parent
                        width: 24; height: 24
                        sourceSize.width: 24; sourceSize.height: 24
                        opacity: parent.on ? 1 : 0.55
                        source: modelData.icon === "" ? "images/pending.png"
                              : (picker.client ? picker.client.emojiUrl(modelData.icon, 24) : "")
                        asynchronous: true
                    }
                    Rectangle { visible: parent.on; anchors.bottom: parent.bottom; x: 8; width: 24; height: 3
                                radius: 1; color: T.textBright }
                    MouseArea { id: tabMouse; anchors.fill: parent; onClicked: picker.tab = modelData.key }
                }
            }
        }
    }
    Rectangle { width: parent.width; height: 1; color: T.line }

    Text {
        x: T.pad + 4
        height: 30
        verticalAlignment: Text.AlignVCenter
        textFormat: Text.PlainText
        text: picker.heading
        color: T.text2
        font.pixelSize: T.fontTiny - 1
        font.bold: true
    }

    // A fixed height whatever the tab, so the sheet doesn't jump; the rest scrolls. Not a list delegate: clip is fine.
    Flickable {
        id: grid
        width: parent.width
        // Up to five rows; fewer when the sheet has less room (a short screen, the keyboard),
        // so the search and tabs stay in view. 203 px: the sheet's title and edges and the
        // search, tabs and label above the grid.
        height: Math.max(2 * 48, Math.min(5 * 48, Math.floor((picker.room - 203) / 48) * 48))
        contentWidth: width
        contentHeight: cells.height
        flickableDirection: Flickable.VerticalFlick
        clip: true
        Grid {
            id: cells
            x: Math.round((parent.width - 7 * 48) / 2)
            columns: 7
            Repeater {
                model: picker.names
                delegate: EmojiCell { name: modelData; client: picker.client; onPicked: picker.picked(name) }
            }
        }
        Text {
            visible: picker.names.length === 0
            x: T.pad + 4; y: 12
            width: parent.width - 2 * T.pad
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            text: picker.filter !== "" ? "No emoji match “" + picker.filter + "”" : "Nothing here yet"
            color: T.text2
            font.pixelSize: T.fontSmall
        }
    }
}
