// Pick a few lines and get a picture of them: the relay draws it (card.py) and
// this page shows its address as a QR code, because the N8 can't hand a
// picture to another app. After BitChord's LyricsShareCard.kt (GPL-3.0).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/haptic.js" as Haptic

Page {
    id: page
    property Item store
    property bool showMiniPlayer: false
    property string trackId: ""
    property variant lines: []
    property variant picked: []     // line numbers
    property int maxLines: 8        // relay card.MAX_LINES
    property bool busy: false
    property string cardId: ""
    property string url: ""

    orientationLock: PageOrientation.LockPortrait

    function toggle(i) {
        var next = Util.toggled(picked, i);
        if (next.length > maxLines) {
            store.toast("A card holds " + maxLines + " lines.");
            return;
        }
        Haptic.play(next.length > picked.length ? "toggleOn" : "toggleOff");
        picked = next;
    }

    function make() {
        busy = true;
        Relay.post("/v1/lyrics-card", {id: trackId, lines: picked}, function (err, body) {
            page.busy = false;
            if (err) {
                page.store.toast(err.message || Util.errorText(err.code, err.message));
                return;
            }
            page.url = body.url;
            page.cardId = body.id;
        });
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            // From the code back to the lines first.
            onClicked: {
                if (page.cardId !== "")
                    page.cardId = "";
                else
                    pageStack.pop();
            }
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.bottomMargin: makeButton.height + 2 * platformStyle.paddingLarge
        visible: page.cardId === ""
        clip: true
        model: page.lines

        header: Text {
            x: platformStyle.paddingLarge
            width: list.width - 2 * x
            height: 76
            verticalAlignment: Text.AlignVCenter
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: 28
            font.bold: true
            text: "Pick your lines"
        }

        delegate: Item {
            id: line
            property bool on: Util.contains(page.picked, index)
            property bool words: modelData.x !== undefined && modelData.x !== ""
            width: list.width
            height: words ? Math.max(48, text.paintedHeight + 16) : 0
            visible: words

            Rectangle {
                anchors.fill: parent
                visible: line.on
                color: "#331db954"
            }
            Text {
                id: text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                anchors.verticalCenter: parent.verticalCenter
                wrapMode: Text.WordWrap
                color: line.on ? "#ffffff" : platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
                font.bold: line.on
                textFormat: Text.PlainText   // remote string: never auto-detect rich text
                text: line.words ? modelData.x : ""
            }
            MouseArea {
                anchors.fill: parent
                onClicked: page.toggle(index)
            }
        }
    }

    CapsuleButton {
        id: makeButton
        x: platformStyle.paddingLarge
        width: parent.width - 2 * x
        anchors.bottom: parent.bottom
        anchors.bottomMargin: platformStyle.paddingLarge
        visible: page.cardId === ""
        enabled: page.picked.length > 0 && !page.busy
        text: page.busy ? "Drawing…" : page.picked.length === 0 ? "Tap the lines you want"
              : "Make a card of " + Util.plural(page.picked.length, "line", "lines")
        onClicked: page.make()
    }

    Column {
        anchors.centerIn: parent
        width: parent.width - 4 * platformStyle.paddingLarge
        spacing: platformStyle.paddingLarge
        visible: page.cardId !== ""

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge
            font.bold: true
            text: "Scan this with another phone"
        }

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 252
            height: 252
            color: "#ffffff"

            // Natural size: the relay draws whole pixels per square, which scaling would smear.
            Image {
                anchors.centerIn: parent
                smooth: false
                asynchronous: true
                sourceSize.width: 240
                sourceSize.height: 240
                source: page.cardId !== "" ? page.store.base + "/v1/lyrics-card/" + page.cardId + "/qr" : ""
            }
        }

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WrapAnywhere
            color: platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            textFormat: Text.PlainText
            text: page.url
        }
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: "The picture stays there for an hour. At home, the other phone has to be on the same WLAN."
        }
    }
}
