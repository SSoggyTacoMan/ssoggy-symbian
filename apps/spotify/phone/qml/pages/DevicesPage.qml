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
                    offline: !!d.offline, restricted: !!d.restricted,
                    // -1: Spotify can't set this device's volume (U5).
                    volume: d.can_volume !== false && !d.restricted && d.volume !== null
                            && d.volume !== undefined ? d.volume : -1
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

    // Each device's own volume (U5). The playing one goes through the store,
    // so Now Playing and the side keys agree with it.
    function setVolume(index, pct) {
        var d = devices.get(index);
        pct = Math.round(pct);
        devices.setProperty(index, "volume", pct);
        if (d.active)
            store.setVolume(pct);
        else
            Relay.command("volume", {pct: pct, device_id: d.did}, function (err) {
                if (err)
                    page.store.toast(Util.errorText(err.code, err.message));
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
            // The playing device is lit (BitChord's AudioOutputSheet.kt).
            height: model.volume >= 0 ? 120 : 72
            onClicked: page.pick(index)

            Rectangle {
                anchors.fill: parent
                visible: model.active
                color: "#241db954"
            }

            Item {
                anchors.left: item.paddingItem.left
                anchors.right: item.paddingItem.right
                anchors.top: item.paddingItem.top
                height: 72 - 2 * platformStyle.paddingMedium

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

            Slider {
                id: deviceVolume
                visible: model.volume >= 0
                anchors.left: item.paddingItem.left
                anchors.right: item.paddingItem.right
                anchors.bottom: item.paddingItem.bottom
                minimumValue: 0
                maximumValue: 100
                stepSize: 1
                valueIndicatorVisible: true
                valueIndicatorText: Math.round(value) + "%"
                value: Math.max(0, model.volume)
                onPressedChanged: {
                    if (!pressed)
                        page.setVolume(index, value);
                }

                // The playing one follows the side keys and Now Playing.
                Connections {
                    target: page.store
                    onShownVolumeChanged: {
                        if (model.active && !deviceVolume.pressed && page.store.shownVolume >= 0)
                            deviceVolume.value = page.store.shownVolume;
                    }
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
