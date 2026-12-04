// An artist: picture, Play, albums and singles.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/pending.js" as Pending

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property string uri: ""
    property string name: ""
    property string img: ""
    property string genres: ""
    property bool loading: false
    property string error: ""
    property bool playingHere: store.player.context_uri === uri && uri !== ""

    orientationLock: PageOrientation.LockPortrait

    // PageStack may set our properties just after creating us: start loading
    // on the next tick, once uri/path are in place.
    property bool ready: false
    Timer {
        interval: 1
        running: true
        onTriggered: page.ready = true
    }

    ListModel { id: rows }

    function load(fresh) {
        Pending.abort();
        loading = true;
        error = "";
        rows.clear();
        Pending.set(Relay.get("/v1/artist/" + Util.idFromUri(uri) + (fresh ? "?fresh=1" : ""), function (err, body) {
            Pending.clear();
            loading = false;
            if (err) {
                error = Util.errorText(err.code, err.message);
                return;
            }
            var a = body.artist || {};
            if (a.name) page.name = a.name;
            if (a.img) page.img = a.img;
            page.genres = a.genres || "";
            add(body.albums || [], "Albums");
            add(body.singles || [], "Singles and EPs");
        }));
    }

    function add(list, section) {
        for (var i = 0; i < list.length; ++i) {
            var row = {};
            for (var k in list[i])
                row[k] = list[i][k];
            row.section = section;
            rows.append(row);
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            onClicked: page.load(true)
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        clip: true
        model: rows
        cacheBuffer: 600

        header: Item {
            width: list.width
            height: 260

            Cover {
                anchors.fill: parent
                store: page.store
                url: page.img
                size: 360
            }

            // Darken the bottom so the name stays readable on any picture.
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    GradientStop { position: 0.35; color: "#00000000" }
                    GradientStop { position: 1.0; color: "#e6000000" }
                }
            }

            Column {
                anchors.left: parent.left
                anchors.right: playButton.left
                anchors.bottom: parent.bottom
                anchors.margins: platformStyle.paddingLarge

                Text {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    color: "#ffffff"
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 32
                    font.bold: true
                    text: page.name
                }

                Text {
                    width: parent.width
                    elide: Text.ElideRight
                    color: "#d0d0d0"
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                    text: page.genres
                    visible: text !== ""
                }
            }

            Rectangle {
                id: playButton
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: platformStyle.paddingLarge
                width: 60
                height: 60
                radius: 30
                color: playMouse.pressed ? "#169c46" : "#1db954"

                Image {
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: page.playingHere && page.store.playing ? 0 : 2
                    source: page.playingHere && page.store.playing ? "../images/pause.png" : "../images/play.png"
                    smooth: true
                }

                MouseArea {
                    id: playMouse
                    anchors.fill: parent
                    onClicked: page.playingHere ? page.store.togglePlay() : page.store.play(page.uri, "")
                }
            }
        }

        delegate: MediaRow {
            store: page.store
            entry: model
            onClicked: page.store.open(model)
        }

        section.property: "section"
        section.delegate: ListHeading {
            width: list.width
            ListItemText {
                anchors.fill: parent.paddingItem
                role: "Heading"
                text: section
            }
        }

        footer: Placeholder {
            width: list.width
            loading: page.loading
            error: page.error
            empty: !page.loading && page.error === "" && rows.count === 0
            emptyText: "No albums to show."
            onRetry: page.load(false)
        }
    }

    ScrollDecorator {
        flickableItem: list
    }

    onReadyChanged: load(false)
    Component.onDestruction: Pending.abort()
}
