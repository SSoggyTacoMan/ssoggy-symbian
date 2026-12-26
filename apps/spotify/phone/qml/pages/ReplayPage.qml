// Replay: minutes listened and your top songs, artists and albums for this
// week, month, year or all time. After BitChord (GPL-3.0) `ReplayScreen.kt`
// and `ReplayCard.kt` (see NOTICE.md); the relay keeps the log and does the
// sums (relay replay.py), the page only draws them.
//
// The page sits on the top song's colour mesh, like BitChord's cards, made
// once by the relay at the page's size. Nothing animates but the pill.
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
    property color pageColor: "#121212"

    orientationLock: PageOrientation.LockPortrait

    property variant periods: ["week", "month", "year", "all"]
    property int periodIndex: Math.max(0, Math.min(3, parseInt(settings.value("replay/period", "1"), 10) || 0))
    property variant summary: null     // the relay's summary, or null before the first answer
    property bool loading: false
    property string error: ""
    property int asked: 0            // drops answers to a period no longer showing

    function load(fresh) {
        var mine = ++asked;
        loading = true;
        error = "";
        // Minutes east of UTC, so "this week" ends at the phone's midnight.
        var tz = -new Date().getTimezoneOffset();
        var path = "/v1/replay?period=" + periods[periodIndex] + "&tz=" + tz + (fresh ? "&fresh=1" : "");
        Relay.get(path, function (err, body) {
            if (mine !== page.asked)
                return;
            loading = false;
            if (err) {
                error = Util.errorText(err.code, err.message);
                return;
            }
            summary = body;
        });
    }

    function pick(i) {
        if (i === periodIndex)
            return;
        periodIndex = i;
        settings.setValue("replay/period", "" + i);
        // The last period's numbers must not stand in for this one's, even
        // if this one fails to load. A refresh keeps them (load(true)).
        summary = null;
        load(false);
    }

    // Play the top songs from the one tapped. Songs that can't be played
    // (files from the listener's computer) stay on the list but are left out
    // of the queue: one bad URI would make Spotify refuse the whole batch.
    function playTopSongs(index) {
        var uris = [];
        var start = 0;
        var songs = summary ? summary.top_songs : [];
        for (var i = 0; i < songs.length; ++i) {
            if (songs[i].playable === false)
                continue;
            if (i <= index)
                start = uris.length;
            uris.push(songs[i].uri);
        }
        if (uris.length && (index >= songs.length || songs[index].playable !== false))
            store.playTracks(uris, Math.min(start, uris.length - 1));
    }

    // PageStack sets `store` just after creating the page.
    Timer {
        interval: 1
        running: true
        onTriggered: page.load(false)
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
        ToolButton {
            iconSource: Qt.resolvedUrl("../images/play.png")
            enabled: !!page.summary && page.summary.plays > 0
            onClicked: pageStack.push(Qt.resolvedUrl("ReplayStoriesPage.qml"), {store: page.store, summary: page.summary})
        }
    }

    Rectangle {
        anchors.fill: parent
        color: page.pageColor
    }

    // The top song's colours behind the page (relay /v1/mesh), under a scrim.
    Image {
        id: backdrop
        anchors.fill: parent
        asynchronous: true
        fillMode: Image.Stretch
        property int w: page.width > 0 ? Math.round(page.width / 8) * 8 : 360
        property int h: page.height > 0 ? Math.round(page.height / 8) * 8 : 640
        property string cover: page.summary && page.summary.top_songs.length ? page.summary.top_songs[0].img : ""
        source: cover ? page.store.mesh(cover, w, h) : ""
        opacity: status === Image.Ready ? 1 : 0
        Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: 600 } }
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#66000000" }
            GradientStop { position: 0.5; color: "#8c000000" }
            GradientStop { position: 1; color: "#c8000000" }
        }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        contentWidth: width
        contentHeight: content.height + platformStyle.paddingLarge
        clip: true

        Column {
            id: content
            width: flick.width
            spacing: platformStyle.paddingMedium

            // --- title ------------------------------------------------------
            Item {
                width: parent.width
                height: 78

                Column {
                    anchors.left: parent.left
                    anchors.leftMargin: platformStyle.paddingLarge
                    anchors.bottom: parent.bottom

                    Text {
                        color: "#ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: 30
                        font.bold: true
                        text: "Replay"
                    }
                    Text {
                        color: "#baffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                        text: page.summary ? page.summary.label + (page.summary.since ? "  ·  since " + page.summary.since : "") : " "
                    }
                }
            }

            PillSegmented {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                model: ["Week", "Month", "Year", "All time"]
                currentIndex: page.periodIndex
                onSelected: page.pick(index)
            }

            // --- the big number ---------------------------------------------
            Rectangle {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                height: 128
                radius: 14
                color: "#26ffffff"
                visible: page.summary !== null

                Column {
                    anchors.left: parent.left
                    anchors.leftMargin: platformStyle.paddingLarge
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2

                    Text {
                        color: "#ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: 44
                        font.bold: true
                        text: page.summary ? Util.groupThousands(page.summary.minutes) : ""
                    }
                    Text {
                        color: "#d0ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                        text: page.summary && page.summary.minutes === 1 ? "minute listened" : "minutes listened"
                    }
                    Text {
                        color: "#a0ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                        text: page.summary
                              ? Util.plural(page.summary.songs, "song", "songs") + "  ·  "
                                + Util.plural(page.summary.artists, "artist", "artists") + "  ·  "
                                + Util.plural(page.summary.plays, "play", "plays")
                              : ""
                    }
                }
            }

            // --- top song card ------------------------------------------------
            Rectangle {
                id: topCard
                property variant song: page.summary && page.summary.top_songs.length ? page.summary.top_songs[0] : null
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                height: 104
                radius: 14
                color: cardMouse.pressed ? "#3dffffff" : "#26ffffff"
                visible: song !== null

                Cover {
                    id: topCover
                    anchors.left: parent.left
                    anchors.leftMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    width: 80
                    height: 80
                    size: 160
                    store: page.store
                    url: topCard.song ? topCard.song.img : ""
                }

                Column {
                    anchors.left: topCover.right
                    anchors.leftMargin: platformStyle.paddingMedium
                    anchors.right: parent.right
                    anchors.rightMargin: platformStyle.paddingMedium
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2

                    Text {
                        color: "#a0ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                        text: "Your top song"
                    }
                    Text {
                        textFormat: Text.PlainText   // remote string: never auto-detect rich text
                        width: parent.width
                        elide: Text.ElideRight
                        color: "#ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeLarge
                        font.bold: true
                        text: topCard.song ? topCard.song.name : ""
                    }
                    Text {
                        textFormat: Text.PlainText   // remote string: never auto-detect rich text
                        width: parent.width
                        elide: Text.ElideRight
                        color: "#d0ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                        text: topCard.song ? topCard.song.artists : ""
                    }
                    Text {
                        textFormat: Text.PlainText   // remote string: never auto-detect rich text
                        color: "#a0ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                        text: topCard.song ? Util.replayLine(topCard.song.plays, topCard.song.listened_ms) : ""
                    }
                }

                MouseArea {
                    id: cardMouse
                    anchors.fill: parent
                    onClicked: {
                        Haptic.play("tap");
                        page.playTopSongs(0);
                    }
                }
            }

            // --- top lists ------------------------------------------------------
            Repeater {
                model: page.summary ? [
                    {title: "Top songs", rows: page.summary.top_songs},
                    {title: "Top artists", rows: page.summary.top_artists},
                    {title: "Top albums", rows: page.summary.top_albums}
                ] : []

                delegate: Column {
                    width: content.width
                    visible: modelData.rows.length > 0
                    property variant section: modelData

                    ListHeading {
                        width: parent.width
                        ListItemText { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                            anchors.fill: parent.paddingItem
                            role: "Heading"
                            text: section.title
                        }
                    }

                    Repeater {
                        model: section.rows
                        delegate: Item {
                            id: rankRow
                            width: content.width
                            height: 64
                            property variant row: modelData

                            Rectangle {
                                anchors.fill: parent
                                color: "#22ffffff"
                                visible: rowMouse.pressed
                            }

                            Text {
                                id: rank
                                anchors.left: parent.left
                                anchors.leftMargin: platformStyle.paddingLarge
                                anchors.verticalCenter: parent.verticalCenter
                                width: 22
                                horizontalAlignment: Text.AlignRight
                                color: "#d0ffffff"
                                font.family: platformStyle.fontFamilyRegular
                                font.pixelSize: platformStyle.fontSizeLarge
                                font.bold: true
                                text: index + 1
                            }

                            Cover {
                                id: rowCover
                                anchors.left: rank.right
                                anchors.leftMargin: platformStyle.paddingMedium
                                anchors.verticalCenter: parent.verticalCenter
                                width: 48
                                height: 48
                                size: 100
                                store: page.store
                                url: rankRow.row.img
                            }

                            Column {
                                anchors.left: rowCover.right
                                anchors.leftMargin: platformStyle.paddingMedium
                                anchors.right: parent.right
                                anchors.rightMargin: platformStyle.paddingLarge
                                anchors.verticalCenter: parent.verticalCenter

                                Text {
                                    textFormat: Text.PlainText   // remote string: never auto-detect rich text
                                    width: parent.width
                                    elide: Text.ElideRight
                                    color: "#ffffff"
                                    font.family: platformStyle.fontFamilyRegular
                                    font.pixelSize: platformStyle.fontSizeMedium
                                    text: rankRow.row.name
                                }
                                Text {
                                    textFormat: Text.PlainText   // remote string: never auto-detect rich text
                                    width: parent.width
                                    elide: Text.ElideRight
                                    color: "#b8ffffff"
                                    font.family: platformStyle.fontFamilyRegular
                                    font.pixelSize: platformStyle.fontSizeSmall
                                    text: (rankRow.row.artists ? rankRow.row.artists + "  ·  " : "")
                                          + Util.replayLine(rankRow.row.plays, rankRow.row.listened_ms)
                                }
                            }

                            MouseArea {
                                id: rowMouse
                                anchors.fill: parent
                                onClicked: {
                                    Haptic.play("tap");
                                    if (rankRow.row.kind === "track")
                                        page.playTopSongs(index);
                                    else if (rankRow.row.id)
                                        page.store.open(rankRow.row);
                                }
                            }
                        }
                    }
                }
            }

            // --- states ----------------------------------------------------------
            Text {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                visible: page.summary !== null && page.summary.plays === 0 && !page.loading
                wrapMode: Text.WordWrap
                color: "#d0ffffff"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
                text: page.periodIndex === 3
                      ? "Nothing yet. Play some music: the relay files what you hear, on any device, and Replay fills up."
                      : "Nothing played in this stretch yet."
            }

            Text {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                visible: page.summary !== null && page.summary.stale === true
                wrapMode: Text.WordWrap
                color: "#a0ffffff"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Couldn't reach Spotify, so the latest songs may be missing."
            }

            Placeholder {
            lite: page.store.liteMode
                width: parent.width
                visible: page.summary === null || page.error !== ""
                loading: page.loading && page.summary === null
                error: page.error
                empty: false
                onRetry: page.load(false)
            }
        }
    }

    ScrollDecorator {
        flickableItem: flick
    }
}
