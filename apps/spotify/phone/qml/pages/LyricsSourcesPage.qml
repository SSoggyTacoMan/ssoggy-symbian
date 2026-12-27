// Which services the relay asks for lyrics, and in what order (relay lyrics.py
// LyricsChoice). Idea and wording from BitChord's LyricsSourcesDialog.kt (GPL-3.0).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/haptic.js" as Haptic

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property variant sources: []
    property bool loading: false
    property bool saving: false
    property string error: ""

    orientationLock: PageOrientation.LockPortrait

    function load() {
        loading = true;
        error = "";
        Relay.get("/v1/lyrics-sources", function (err, body) {
            page.loading = false;
            if (err)
                page.error = Util.errorText(err.code, err.message);
            else
                page.sources = body.sources || [];
        });
    }

    // Shows the new list at once; the relay's answer (or the old list) replaces it.
    function save(list) {
        var before = sources;
        var rows = [];
        for (var i = 0; i < list.length; ++i)
            rows.push({"name": list[i].name, "on": list[i].on});
        saving = true;
        sources = list;
        Relay.post("/v1/lyrics-sources", {sources: rows}, function (err, body) {
            page.saving = false;
            page.sources = err ? before : body.sources;
            if (err)
                page.store.toast(Util.errorText(err.code, err.message));
            else
                page.store.lyricsSourcesRev++;
        });
    }

    function toggle(i) {
        var list = [];
        for (var k = 0; k < sources.length; ++k) {
            var s = sources[k];
            list.push({name: s.name, label: s.label, detail: s.detail, words: s.words, "on": k === i ? !s.on : s.on});
        }
        Haptic.play(list[i].on ? "toggleOn" : "toggleOff");
        save(list);
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        clip: true
        model: page.sources

        header: Column {
            width: list.width
            spacing: 4

            Item { width: 1; height: platformStyle.paddingLarge }

            Text {
                x: platformStyle.paddingLarge
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: 28
                font.bold: true
                text: "Lyrics"
            }

            Text {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.sources.length > 1
                      ? "The relay asks these from top to bottom. Tap one to switch it on or off."
                      : "Word-by-word lyrics come from unofficial services, which this relay doesn't use. Its owner can allow them with SYMSPOT_WORD_LYRICS=1."
                visible: page.sources.length > 0
            }

            Item { width: 1; height: platformStyle.paddingMedium }
        }

        delegate: ListItem {
            id: item
            height: 76
            enabled: !page.saving
            onClicked: page.toggle(index)

            Item {
                anchors.fill: item.paddingItem

                Column {
                    anchors.left: parent.left
                    anchors.right: up.left
                    anchors.rightMargin: platformStyle.paddingMedium
                    anchors.verticalCenter: parent.verticalCenter

                    ListItemText {
                        textFormat: Text.PlainText
                        width: parent.width
                        mode: item.mode
                        role: "Title"
                        elide: Text.ElideRight
                        text: modelData.label
                    }
                    ListItemText {
                        textFormat: Text.PlainText
                        width: parent.width
                        mode: item.mode
                        role: "SubTitle"
                        elide: Text.ElideRight
                        text: modelData.detail
                    }
                }

                Button {
                    id: up
                    anchors.right: onOff.left
                    anchors.rightMargin: platformStyle.paddingMedium
                    anchors.verticalCenter: parent.verticalCenter
                    width: visible ? 56 : 0
                    visible: index > 0
                    enabled: !page.saving
                    text: "\u2191"
                    onClicked: {
                        Haptic.play("select");
                        page.save(Util.movedUp(page.sources, index));
                    }
                }

                Switch {
                    id: onOff
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    checked: modelData.on
                    // The whole row is the button: a tap here must not flip the switch by itself.
                    MouseArea { anchors.fill: parent; onClicked: page.toggle(index) }
                }
            }
        }

        footer: Placeholder {
            lite: page.store.liteMode
            width: list.width
            loading: page.loading
            error: page.error
            empty: false
            onRetry: page.load()
        }
    }

    Component.onCompleted: load()
}
