// "On this phone": the music files on the N8 itself, played without the
// relay. Songs are sorted by artist, album and track number; the search
// field filters them. Tap a song to play the list from there; swipe it
// right to add it to the queue.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true

    orientationLock: PageOrientation.LockPortrait

    function playFrom(index) {
        store.playLocal(localLibrary.entries(), index);
    }

    function shuffleAll() {
        var n = localLibrary.count;
        if (n === 0)
            return;
        store.localShuffle = true;
        store.playLocal(localLibrary.entries(), Math.floor(Math.random() * n));
    }

    tools: ToolBarLayout {
        ToolButton {
            platformInverted: skin.light
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            platformInverted: skin.light
            iconSource: Qt.resolvedUrl(skin.icon("shuffle"))
            enabled: localLibrary.count > 0
            onClicked: page.shuffleAll()
        }
        ToolButton {
            platformInverted: skin.light
            iconSource: "toolbar-refresh"
            enabled: !localLibrary.scanning
            onClicked: localLibrary.scan()
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        clip: true
        model: localLibrary
        cacheBuffer: 600

        header: Column {
            width: list.width

            Item {
                width: parent.width
                height: 64

                Text {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.margins: platformStyle.paddingLarge
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: platformStyle.paddingMedium
                    elide: Text.ElideRight
                    color: skin.text
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 28
                    font.bold: true
                    text: "On this phone"
                }
            }

            Item {
                width: parent.width
                height: search.height + platformStyle.paddingMedium
                visible: localLibrary.total > 0

                TextField {
                    platformInverted: skin.light
                    id: search
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.margins: platformStyle.paddingLarge
                    placeholderText: "Search songs, artists, albums"
                    text: localLibrary.filter
                    onTextChanged: filterTimer.restart()
                    // Typing goes through the phone's input, which may hold
                    // a word until it's done: filter a moment after the last key.
                    Timer {
                        id: filterTimer
                        interval: 250
                        onTriggered: localLibrary.filter = search.text
                    }
                }
            }

            // Scan progress, under the title.
            Text {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                height: visible ? paintedHeight + platformStyle.paddingMedium : 0
                visible: localLibrary.scanning || localLibrary.total > 0
                color: skin.textDim
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: localLibrary.scanning
                      ? "Looking for music… " + (localLibrary.found > 0 ? Util.plural(localLibrary.found, "song", "songs") : "")
                      : localLibrary.filter !== ""
                      ? localLibrary.count + " of " + Util.plural(localLibrary.total, "song", "songs")
                      : Util.plural(localLibrary.total, "song", "songs")
            }
        }

        section.property: "section"
        section.criteria: ViewSection.FullString
        section.delegate: ListHeading {
            platformInverted: skin.light
            width: list.width
            ListItemText {
                platformInverted: skin.light
                anchors.fill: parent.paddingItem
                role: "Heading"
                text: section
            }
        }

        delegate: MediaRow {
            store: page.store
            entry: model
            onClicked: page.playFrom(index)
        }

        footer: Placeholder {
            width: list.width
            loading: localLibrary.scanning && localLibrary.count === 0
            empty: !localLibrary.scanning && localLibrary.count === 0
            emptyText: localLibrary.filter !== ""
                       ? "No songs match “" + localLibrary.filter + "”."
                       : "No music found on this phone. Copy MP3s to the phone (for example into E:\\Music) and tap refresh."
        }
    }

    ScrollDecorator {
        platformInverted: skin.light
        flickableItem: list
    }

    // Look again each time the app runs, in the background: the list from
    // the last scan shows meanwhile.
    Component.onCompleted: {
        if (!localLibrary.scanned)
            localLibrary.scan();
    }
}
