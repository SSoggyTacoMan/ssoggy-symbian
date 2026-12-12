// The You tab: who you are and how Symbslack behaves. Presence and Do Not Disturb at the
// top, as in Slack; then notifications, appearance and the relay connection.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Item {
    id: you
    property variant client
    property variant app
    // Read once: a theme change rebuilds this tab (main.qml setTheme).
    property string themeMode: client ? client.setting("theme", "auto") : "auto"
    property alias contentY: flick.contentY   // the harness scrolls to Appearance

    function dndLabel() {
        if (!client || !client.dndActive) return "Off";
        if (client.dndUntil === "") return "On";
        var left = (parseFloat(client.dndUntil) - U.nowSec()) / 60;
        if (left < 60) return "On · " + Math.max(1, Math.round(left)) + " min left";
        return "On until " + U.clock(client.dndUntil);
    }

    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: col.height + 24
        clip: true

        Column {
            id: col
            width: flick.width

            // ---- profile card
            Item {
                width: parent.width
                height: 104
                Avatar {
                    id: big
                    x: T.pad + 2; anchors.verticalCenter: parent.verticalCenter
                    size: 64
                    name: you.client ? you.client.meName : ""
                    uid: you.client ? you.client.meId : ""
                    source: you.client && you.client.meAvatar !== "" ? you.client.avatarUrl(you.client.meAvatar, 64) : ""
                    presence: you.client && you.client.bootstrapped ? you.client.presence : ""
                }
                Column {
                    anchors.left: big.right; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: T.pad
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 4
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: you.client && you.client.meName !== "" ? you.client.meName : "Not signed in"
                        elide: Text.ElideRight
                        color: T.textBright
                        font.pixelSize: T.fontLarge
                        font.bold: true
                    }
                    Row {
                        spacing: 6
                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 10; height: 10; radius: 5
                            smooth: true
                            color: you.client && you.client.presence === "active" ? T.green : "transparent"
                            border.width: you.client && you.client.presence === "active" ? 0 : 2
                            border.color: T.text2
                        }
                        Text {
                            textFormat: Text.PlainText
                            text: you.client ? T.presenceLabel(you.client.presence)
                                  + (you.client.dndActive ? " · Notifications paused" : "") : ""
                            color: T.text2
                            font.pixelSize: T.fontSmall
                        }
                    }
                    Text {
                        visible: you.client && you.client.teamName !== ""
                        width: parent.width
                        textFormat: Text.PlainText
                        text: you.client ? you.client.teamName + (you.client.teamDomain !== "" ? " · " + you.client.teamDomain + ".slack.com" : "") : ""
                        elide: Text.ElideRight
                        color: T.text3
                        font.pixelSize: T.fontTiny
                    }
                }
            }
            Rectangle { width: parent.width; height: 1; color: T.line }

            SettingRow {
                icon: you.client && you.client.dndActive ? T.icon("moon") : "images/moon-dim.png"
                title: "Pause notifications"
                detail: you.dndLabel()
                onClicked: { you.app.tap(); dndMenu.open(); }
            }
            SettingRow {
                icon: you.client && you.client.presence === "away" ? T.icon("presence-away") : T.icon("presence-active")
                title: you.client && you.client.presence === "away" ? "Set yourself as active" : "Set yourself as away"
                chevron: false
                onClicked: you.client.setPresence(you.client.presence === "away" ? "active" : "away")
            }

            SectionLabel { text: "Notify me about" }
            SettingRow {
                title: "Mentions"; detail: "@you, @channel and @here"
                toggle: true; checked: you.client && you.client.alertMentions
                onToggled: you.client.setFlag("alertMentions", on)
            }
            SettingRow {
                title: "Direct messages"
                toggle: true; checked: you.client && you.client.alertDms
                onToggled: you.client.setFlag("alertDms", on)
            }
            SettingRow {
                title: "Replies in threads you follow"
                toggle: true; checked: you.client && you.client.alertThreads
                onToggled: you.client.setFlag("alertThreads", on)
            }
            SettingRow {
                title: "All new messages"; detail: "Every message in every channel that isn't muted"
                toggle: true; checked: you.client && you.client.alertAll
                onToggled: you.client.setFlag("alertAll", on)
            }
            SettingRow {
                title: "Sound"
                toggle: true; checked: you.client && you.client.alertTone
                onToggled: you.client.setFlag("alertTone", on)
            }
            SettingRow {
                title: "Vibrate"
                toggle: true; checked: you.client && you.client.alertVibrate
                onToggled: you.client.setFlag("alertVibrate", on)
            }

            SectionLabel { text: "Appearance" }
            SettingRow {
                title: "Unreads section"; detail: "Unread channels at the top of Home"
                toggle: true; checked: you.client && you.client.unreadsSection
                onToggled: you.client.setFlag("unreadsSection", on)
            }
            SettingRow {
                title: "Emoji in messages"; detail: "Pictures instead of :names: (may scroll slower)"
                toggle: true; checked: you.client && you.client.emojiInText
                onToggled: you.client.setFlag("emojiInText", on)
            }
            Item {
                width: parent.width
                height: T.touch + 8
                Text {
                    x: T.pad + 2; anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: "Text size"
                    color: T.textBright
                    font.pixelSize: T.fontNormal - 1
                }
                Row {
                    anchors.right: parent.right; anchors.rightMargin: T.pad
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6
                    Repeater {
                        model: [-1, 0, 1]
                        delegate: Rectangle {
                            property bool on: you.client && you.client.fontStep === modelData
                            width: 52; height: 40; radius: 8
                            smooth: true
                            color: on ? T.textBright : (sizeMouse.pressed ? T.pressed : T.bg)
                            border.width: on ? 0 : 1
                            border.color: T.lineStrong
                            Text {
                                anchors.centerIn: parent
                                textFormat: Text.PlainText
                                text: "Aa"
                                color: parent.on ? T.bg : T.text
                                font.pixelSize: 15 + 3 * (modelData + 1)
                                font.bold: parent.on
                            }
                            MouseArea { id: sizeMouse; anchors.fill: parent
                                        onClicked: { you.app.tap(); you.client.setFontStep(modelData); } }
                        }
                    }
                }
            }

            // Dark is true black for the AMOLED; Light is Slack's light look with Belle's
            // inverted components; Phone follows the phone's theme. Changing it rebuilds the pages.
            Item {
                width: parent.width
                height: T.touch + 8
                Text {
                    x: T.pad + 2; anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: "Theme"
                    color: T.textBright
                    font.pixelSize: T.fontNormal - 1
                }
                Row {
                    anchors.right: parent.right; anchors.rightMargin: T.pad
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6
                    Repeater {
                        model: [{ key: "dark", label: "Dark" }, { key: "light", label: "Light" }, { key: "auto", label: "Phone" }]
                        delegate: Rectangle {
                            property bool on: you.themeMode === modelData.key
                            width: 70; height: 40; radius: 8
                            smooth: true
                            color: on ? T.textBright : (themeMouse.pressed ? T.pressed : T.bg)
                            border.width: on ? 0 : 1
                            border.color: T.lineStrong
                            Text {
                                anchors.centerIn: parent
                                textFormat: Text.PlainText
                                text: modelData.label
                                color: parent.on ? T.bg : T.text
                                font.pixelSize: T.fontTiny
                                font.bold: parent.on
                            }
                            MouseArea { id: themeMouse; anchors.fill: parent
                                        onClicked: if (!parent.on) { you.app.tap(); you.app.setTheme(modelData.key); } }
                        }
                    }
                }
            }

            SettingRow {
                title: "Reduce animation"
                detail: "Sheets and status pill switch instantly instead of sliding or pulsing"
                toggle: true; checked: you.client && you.client.liteMode
                onToggled: you.client.setFlag("liteMode", on)
            }

            SectionLabel { text: "Connection" }
            SettingRow {
                title: "Relay"
                detail: you.client ? you.client.relayUrl.replace(/^https?:\/\//, "")
                        + " · " + (you.client.connState === "online" ? "Connected" : you.client.connState === "connecting" ? "Connecting" : "Not connected") : ""
                onClicked: you.app.openSetup(false)
            }
            SettingRow {
                title: "Sign out of Slack"
                danger: true
                chevron: false
                onClicked: you.app.confirmSignOut()
            }
            Text {
                x: T.pad + 2
                width: parent.width - 2 * T.pad
                textFormat: Text.PlainText
                text: "Symbslack · unofficial Slack client for Symbian"
                color: T.text3
                font.pixelSize: T.fontTiny
                height: 48
                verticalAlignment: Text.AlignVCenter
            }
        }
    }
    ScrollDecorator { platformInverted: T.isLight; flickableItem: flick }

    ContextMenu {
        platformInverted: T.isLight
        id: dndMenu
        MenuLayout {
            MenuItem { platformInverted: T.isLight; text: "For 30 minutes"; onClicked: you.client.setDnd(30) }
            MenuItem { platformInverted: T.isLight; text: "For 1 hour"; onClicked: you.client.setDnd(60) }
            MenuItem { platformInverted: T.isLight; text: "For 2 hours"; onClicked: you.client.setDnd(120) }
            MenuItem {
                platformInverted: T.isLight
                text: "Until tomorrow"
                onClicked: {
                    // 09:00 tomorrow, local time, as Slack offers.
                    var now = new Date(), t = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 9, 0, 0);
                    you.client.setDnd(Math.max(1, Math.round((t.getTime() - now.getTime()) / 60000)));
                }
            }
            MenuItem { platformInverted: T.isLight; text: "Resume notifications"; visible: you.client && you.client.dndActive
                       onClicked: you.client.setDnd(0) }
        }
    }
}
