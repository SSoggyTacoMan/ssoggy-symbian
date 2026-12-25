// Pick where the music plays: this phone or any other Spotify device.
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
    property bool loading: false
    property string error: ""
    property string switching: ""

    orientationLock: PageOrientation.LockPortrait

    ListModel { id: devices }

    function load() {
        Pending.abort();
        loading = true;
        error = "";
        Pending.set(Relay.get("/v1/devices", function (err, body) {
            Pending.clear();
            loading = false;
            devices.clear();
            if (err) {
                error = Util.errorText(err.code, err.message);
                return;
            }
            var list = body.devices || [];
            for (var i = 0; i < list.length; ++i) {
                var d = list[i];
                devices.append({
                    did: d.id, name: d.name, type: d.type || "",
                    active: !!d.active, is_phone: !!d.is_phone,
                    offline: !!d.offline, restricted: !!d.restricted
                });
            }
        }));
    }

    function pick(index) {
        var d = devices.get(index);
        if (d.active || switching !== "")
            return;
        if (d.restricted) {
            store.toast("That device can't be controlled from here.");
            return;
        }
        switching = d.did;
        store.leaveLocal();   // Spotify gets the phone's speaker back
        Relay.command("transfer", {device_id: d.is_phone ? "phone" : d.did, play: store.playing || d.is_phone},
                      function (err) {
            page.switching = "";
            if (!err)
                pageStack.pop();
            else
                page.load();
        });
    }

    function describe(d) {
        if (d.is_phone)
            return d.offline ? "This phone · player not running on your computer" : "This phone";
        var t = d.type;
        if (t === "computer") return "Computer";
        if (t === "smartphone") return "Phone";
        if (t === "speaker") return "Speaker";
        if (t === "tv") return "TV";
        if (t === "castvideo" || t === "castaudio") return "Cast device";
        return t ? t.charAt(0).toUpperCase() + t.slice(1) : "Spotify device";
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            onClicked: page.load()
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        clip: true
        model: devices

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
                text: "Connect to a device"
            }

            Text {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Music on “this phone” is streamed from the Symspot relay, over WLAN or mobile data."
            }

            Item { width: 1; height: platformStyle.paddingMedium }
        }

        delegate: ListItem {
            id: item
            // The playing device is lit and carries its volume (BitChord's AudioOutputSheet.kt).
            property bool loud: model.active && page.store.shownVolume >= 0
            height: loud ? 124 : 72
            onClicked: page.pick(index)

            Rectangle {
                anchors.fill: parent
                visible: model.active
                color: "#241db954"
            }

            Slider {
                id: volume
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: platformStyle.paddingMedium
                visible: item.loud
                minimumValue: 0
                maximumValue: 100
                stepSize: 1
                valueIndicatorVisible: true
                valueIndicatorText: Math.round(value) + "%"
                onPressedChanged: if (!pressed && item.loud) page.store.setVolume(value)
                Component.onCompleted: value = Math.max(0, page.store.shownVolume)

                Connections {
                    target: page.store
                    onShownVolumeChanged: if (!volume.pressed) volume.value = Math.max(0, page.store.shownVolume)
                }
            }

            Item {
                anchors.left: item.paddingItem.left
                anchors.right: item.paddingItem.right
                anchors.top: item.paddingItem.top
                height: 72 - 2 * platformStyle.paddingLarge

                Image {
                    id: icon
                    anchors.verticalCenter: parent.verticalCenter
                    source: model.active ? "../images/devices_on.png" : "../images/devices.png"
                    smooth: true
                }

                Column {
                    anchors.left: icon.right
                    anchors.leftMargin: platformStyle.paddingLarge
                    anchors.right: busy.left
                    anchors.verticalCenter: parent.verticalCenter

                    ListItemText { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                        width: parent.width
                        mode: item.mode
                        role: "Title"
                        elide: Text.ElideRight
                        text: model.name
                        color: model.active ? "#1db954" : platformStyle.colorNormalLight
                    }
                    ListItemText {
                        width: parent.width
                        mode: item.mode
                        role: "SubTitle"
                        elide: Text.ElideRight
                        text: model.active ? "Playing now · " + page.describe(model) : page.describe(model)
                    }
                }

                BusyIndicator {
                    id: busy
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    width: page.switching === model.did ? 32 : 0
                    height: 32
                    running: page.switching === model.did
                    visible: running
                }
            }
        }

        footer: Placeholder {
 lite: page.store.liteMode
            width: list.width
            loading: page.loading
            error: page.error
            empty: !page.loading && page.error === "" && devices.count === 0
            emptyText: "No devices found. Open Spotify on another device, or check the phone player on your computer."
            onRetry: page.load()
        }
    }

    Component.onCompleted: load()
    Component.onDestruction: Pending.abort()
}
