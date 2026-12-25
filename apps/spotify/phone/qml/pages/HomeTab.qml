// Home: a greeting, setup hints, and rows of recent and saved music.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/pending.js" as Pending

Item {
    id: tab
    property Item store
    property variant sections: []
    property variant picks: []   // the tall cards; [] from an older relay
    property bool loading: false
    property string error: ""
    property bool loadedOnce: false
    // Shortcuts at the top: Liked Songs and the first few recent items.
    property variant quick
    quick: {
        if (!loadedOnce || sections.length === 0)
            return [];
        var list = [{kind: "liked", name: "Liked Songs", uri: "", img: ""}];
        var first = sections[0].items || [];
        for (var i = 0; i < first.length && list.length < 4; ++i)
            list.push(first[i]);
        return list;
    }

    function load(fresh) {
        if (!store || !store.paired)
            return;
        Pending.abort();
        loading = true;
        error = "";
        Pending.set(Relay.get("/v1/home" + (fresh ? "?fresh=1" : ""), function (err, body) {
            Pending.clear();
            loading = false;
            if (err) {
                error = Util.errorText(err.code, err.message);
                return;
            }
            loadedOnce = true;
            sections = body.sections || [];
            picks = body.picks || [];
        }));
    }

    Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: width
        contentHeight: column.height + platformStyle.paddingLarge
        flickableDirection: Flickable.VerticalFlick
        clip: true

        property bool pulled: false
        onContentYChanged: if (moving && contentY < -80) pulled = true
        onMovementEnded: {
            if (pulled)
                tab.load(true);
            pulled = false;
        }

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            y: -height - 16
            color: platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: flick.pulled ? "Release to refresh" : "Pull to refresh"
            visible: flick.contentY < -20
        }

        Column {
            id: column
            width: parent.width
            spacing: platformStyle.paddingLarge

            Item {
                width: parent.width
                height: 64

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: platformStyle.paddingLarge
                    anchors.bottom: parent.bottom
                    color: platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 30
                    font.bold: true
                    text: Util.greeting(new Date())
                }
            }

            SetupNotice {
                anchors.horizontalCenter: parent.horizontalCenter
                store: tab.store
            }

            Grid {
                x: platformStyle.paddingLarge
                columns: 2
                spacing: platformStyle.paddingMedium
                visible: tab.quick.length > 0

                Repeater {
                    model: tab.quick

                    QuickTile {
                        width: (column.width - 2 * platformStyle.paddingLarge - platformStyle.paddingMedium) / 2
                        store: tab.store
                        entry: modelData
                        onClicked: tab.store.open(modelData)
                    }
                }
            }

            Text {
                x: platformStyle.paddingLarge
                visible: tab.picks.length > 0
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeLarge
                font.bold: true
                text: "Top picks for you"
            }

            ListView {
                width: parent.width
                height: 268
                visible: tab.picks.length > 0
                orientation: ListView.Horizontal
                spacing: platformStyle.paddingLarge
                boundsBehavior: Flickable.StopAtBounds
                snapMode: ListView.SnapToItem
                preferredHighlightBegin: platformStyle.paddingLarge
                preferredHighlightEnd: platformStyle.paddingLarge + 1
                header: Item { width: platformStyle.paddingLarge; height: 1 }
                footer: Item { width: platformStyle.paddingLarge; height: 1 }
                model: tab.picks

                delegate: PickCard {
                    store: tab.store
                    entry: modelData
                    onClicked: tab.store.open(modelData)
                }
            }

            Repeater {
                model: tab.sections

                Column {
                    width: column.width
                    spacing: platformStyle.paddingMedium
                    property variant items: modelData.items

                    Text {
                        x: platformStyle.paddingLarge
                        width: parent.width - 2 * x
                        elide: Text.ElideRight
                        color: platformStyle.colorNormalLight
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeLarge
                        font.bold: true
                        textFormat: Text.PlainText   // remote string: never auto-detect rich text
                        text: modelData.title
                    }

                    ListView {
                        width: parent.width
                        height: 184
                        orientation: ListView.Horizontal
                        spacing: platformStyle.paddingLarge
                        boundsBehavior: Flickable.StopAtBounds
                        // Stop on a card, not halfway through one
                        // (BitChord's ShelfRow.kt). Snapping lines a card up
                        // with preferredHighlightBegin, so the first one
                        // keeps the page's left padding.
                        snapMode: ListView.SnapToItem
                        preferredHighlightBegin: platformStyle.paddingLarge
                        preferredHighlightEnd: platformStyle.paddingLarge + 1
                        header: Item { width: platformStyle.paddingLarge; height: 1 }
                        footer: Item { width: platformStyle.paddingLarge; height: 1 }
                        model: parent.items

                        delegate: MediaTile {
                            store: tab.store
                            entry: modelData
                            onClicked: tab.store.open(modelData)
                        }
                    }
                }
            }

            Placeholder {
            lite: tab.store.liteMode
                loading: tab.loading && tab.sections.length === 0
                error: tab.error
                empty: !tab.loading && tab.loadedOnce && tab.sections.length === 0 && tab.store.signedIn
                emptyText: "Play something on Spotify and it will show up here."
                onRetry: tab.load(true)
            }
        }
    }

    ScrollDecorator {
        flickableItem: flick
    }

    Component.onCompleted: load(false)

    Connections {
        target: tab.store
        onSignedInChanged: if (tab.store.signedIn) tab.load(true)
        onConnectedChanged: if (tab.store.connected && (tab.error !== "" || !tab.loadedOnce)) tab.load(false)
    }
}
