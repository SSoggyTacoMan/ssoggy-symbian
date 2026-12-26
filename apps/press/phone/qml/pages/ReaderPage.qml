// One article. The text is a list of blocks (js/util.js), so the phone only lays out what is on screen.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/format.js" as F
import "../js/strings.js" as S
import "../js/theme.js" as T
import "../js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    property int entryId: 0
    property string listName: "unread"
    property variant detail: null
    // Is there a detail to show? Set by hand around it: on the phone a null kept in a variant reads as
    // undefined, and a binding on it updates in no fixed order with the others that read it.
    property bool shown: false
    property bool hasAudio: false   // also set by hand: as a binding Qt 4 reports a loop through the header's height
    property string title: ""
    property string feedTitle: ""
    property string published: ""
    property string error: ""
    property bool loading: false
    property bool isStarred: false
    property bool isUnread: false
    property int tries: 0
    property bool moved: false      // someone scrolled: the page stays where it is from then on
    property int size: client ? U.textSize(client.textStep) : 20
    objectName: "reader"

    Component.onCompleted: load(entryId)

    // Show an article in this page. "Volgende ongelezen" uses it too, so pages don't pile up.
    function load(id) {
        var row = client.find(id);
        entryId = id;
        shown = hasAudio = false;
        detail = null;
        error = "";
        tries = 0;
        moved = false;
        blocks.clear();
        title = row ? row.title : "";
        feedTitle = row ? row.feed_title : "";
        published = row ? row.published_at : "";
        isStarred = row ? row.starred : false;
        isUnread = false;
        list.positionViewAtBeginning();
        client.setRead(id, true);
        fetch();
    }

    function fetch() {
        var id = entryId;
        loading = true;
        client.article(id, function (d, message) {
            if (!page || id !== page.entryId)
                return;                 // another article is open by now
            loading = false;
            error = d ? "" : (client.offline || message === S.errOffline ? S.notSavedYet : message);
            if (!d)
                return;
            show(d);
            if (d.pending && tries < 4) {
                tries++;
                again.restart();
            }
        });
    }

    function show(d) {
        title = d.title;
        feedTitle = d.feed;
        published = d.published_at || "";
        var parts = U.blocks(d.markup, d.images, T.link), i;
        blocks.clear();
        for (i = 0; i < parts.length; i++)
            blocks.append(parts[i]);
        if (!parts.length && d.summary)
            blocks.append({ kind: "text", text: d.summary, rich: false, image: "" });
        detail = d;
        shown = true;
        hasAudio = d.enclosure ? true : false;
    }

    function openOriginal() {
        if (detail && U.safeLink(detail.url))
            Qt.openUrlExternally(detail.url);
        else
            app.toast(S.noAddress);
    }
    function openLink(link) { if (U.safeLink(link)) Qt.openUrlExternally(link); }

    function next() {
        var e = client.nextUnread(entryId, listName);
        if (e)
            load(e.id);
        else
            app.toast(S.noNextUnread);
    }

    function playPause() {
        var p = app.player;
        if (p)
            p.toggle(entryId, client.mediaUrl(detail.enclosure.url));
        else
            app.toast(S.audioFailed);
    }

    Connections {
        target: page.client
        onEntryChanged: if (entryId === page.entryId) { page.isStarred = isStarred; page.isUnread = isUnread; }
    }
    Timer { id: toTop; interval: 1; onTriggered: if (!page.moved) list.positionViewAtBeginning() }
    Timer { id: again; interval: 5000; onTriggered: page.fetch() }
    ListModel { id: blocks }

    Rectangle { anchors.fill: parent; color: T.bg }

    ListView {
        id: list
        anchors.fill: parent
        clip: true
        cacheBuffer: 320
        model: blocks
        onMovementStarted: page.moved = true

        header: Column {
            width: list.width
            onHeightChanged: toTop.restart()        // a header that grows pushes the list down, not itself up
            spacing: 8
            Item { width: 1; height: 4 }
            PlainText {
                x: T.pad; width: parent.width - 2 * T.pad
                text: page.feedTitle + (page.published ? "  ·  " + F.longDate(F.parseIso(page.published), new Date().getTime()) : "")
                color: T.accent
                font.pixelSize: T.tiny
            }
            PlainText {
                x: T.pad; width: parent.width - 2 * T.pad
                text: page.title
                wrapMode: Text.WordWrap
                font.pixelSize: page.size + 5
                font.bold: true
            }
            PlainText {
                x: T.pad; width: parent.width - 2 * T.pad
                visible: page.shown
                wrapMode: Text.WordWrap
                text: page.detail ? (page.detail.author ? page.detail.author + "  ·  " : "") + U.sourceNote(page.detail, S)
                                    + (page.detail.partial ? "" : "  ·  " + S.readingTime(page.detail.word_count)) : ""
                color: T.text2
                font.pixelSize: T.tiny
            }
            // The room is taken before the picture is there, so the text doesn't jump.
            Rectangle {
                x: T.pad; width: parent.width - 2 * T.pad
                height: 189
                visible: lead.source != "" && lead.status !== Image.Error
                color: T.card
                clip: true
                Image {
                    id: lead
                    anchors.fill: parent
                    sourceSize.width: 336
                    asynchronous: true
                    fillMode: Image.PreserveAspectCrop
                    source: page.detail && page.detail.image_url && page.client.showPictures ? page.client.base + page.detail.image_url : ""
                }
            }
            Rectangle {
                id: podcast
                property variant player: page.app ? page.app.player : null
                property bool mine: player ? player.entryId === page.entryId : false
                visible: page.hasAudio
                x: T.pad; width: parent.width - 2 * T.pad
                height: 112     // the column leaves hidden items out, so no room is taken without audio
                radius: 6
                color: T.card
                PushButton {
                    id: playButton
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 8 }
                    height: 48
                    text: (podcast.mine && podcast.player.playing ? S.pause : S.play)
                          + (podcast.mine && podcast.player.position > 0 ? "  " + F.duration(podcast.player.position) : "")
                    onClicked: page.playPause()
                }
                PlainText {
                    anchors { left: parent.left; leftMargin: 12; right: external.left; verticalCenter: external.verticalCenter }
                    text: page.detail && page.detail.enclosure ? F.megabytes(page.detail.enclosure.bytes) : ""
                    color: T.text2
                    font.pixelSize: T.tiny
                }
                PushButton {
                    id: external
                    anchors { right: parent.right; bottom: parent.bottom; margins: 8 }
                    width: 170; height: 48
                    quiet: true
                    text: S.playExternally
                    onClicked: Qt.openUrlExternally(page.client.mediaUrl(page.detail.enclosure.url))
                }
            }
            Item { width: 1; height: 4 }
        }

        delegate: Item {
            width: list.width
            height: (model.kind === "image" ? picture.height : words.height) + (model.kind === "item" ? 6 : 14)
            Rectangle { visible: model.kind === "quote"; x: T.pad; width: 3; height: words.height; color: T.accent }
            Text {
                id: words
                visible: model.kind !== "image"
                x: model.kind === "quote" ? T.pad + 12 : T.pad
                width: list.width - x - T.pad
                textFormat: model.rich ? Text.RichText : Text.PlainText
                text: model.text
                wrapMode: Text.WordWrap
                color: model.kind === "quote" ? T.text2 : T.text
                font.pixelSize: model.kind === "head" ? page.size + 2 : page.size
                font.bold: model.kind === "head"
                onLinkActivated: page.openLink(link)
            }
            Image {
                id: picture
                x: T.pad; width: list.width - 2 * T.pad
                visible: status === Image.Ready
                sourceSize.width: 336
                asynchronous: true
                fillMode: Image.PreserveAspectFit
                source: model.kind === "image" && page.client.showPictures ? page.client.base + model.image : ""
            }
        }

        footer: Column {
            x: T.pad
            width: list.width - 2 * T.pad
            spacing: T.pad
            PlainText {
                width: parent.width
                visible: text !== ""
                text: page.loading && !page.detail ? S.loading : page.error
                wrapMode: Text.WordWrap
                color: T.text2
            }
            PushButton { visible: page.error !== ""; quiet: true; text: S.tryAgain; onClicked: page.fetch() }
            PushButton { visible: page.shown; quiet: true; text: S.openInBrowser; onClicked: page.openOriginal() }
            PushButton { visible: page.shown || page.error !== ""; text: S.nextUnread; onClicked: page.next() }
            Item { width: 1; height: T.pad }
        }
        ScrollDecorator { flickableItem: list }
    }

    Menu {
        id: menu
        content: MenuLayout {
            MenuItem { text: S.openInBrowser; onClicked: page.openOriginal() }
            MenuItem { text: S.nextUnread; onClicked: page.next() }
            MenuItem { text: S.markUnread; onClicked: { page.client.setRead(page.entryId, false); page.app.pop(); } }
            MenuItem {
                text: page.client && page.client.showPictures ? S.hidePictures : S.showPictures
                onClicked: page.client.setSetting("pictures", !page.client.showPictures)
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: page.app.pop() }
        ToolButton { iconSource: Qt.resolvedUrl("../images/text-smaller.png"); enabled: page.client && page.client.textStep > 0; onClicked: page.client.setTextStep(page.client.textStep - 1) }
        ToolButton { iconSource: Qt.resolvedUrl("../images/text-larger.png"); enabled: page.client && page.client.textStep < 4; onClicked: page.client.setTextStep(page.client.textStep + 1) }
        ToolButton { iconSource: Qt.resolvedUrl(page.isStarred ? "../images/star-on.png" : "../images/star.png"); onClicked: page.client.setStarred(page.entryId, !page.isStarred) }
        ToolButton { iconSource: "toolbar-menu"; onClicked: menu.open() }
    }
}
