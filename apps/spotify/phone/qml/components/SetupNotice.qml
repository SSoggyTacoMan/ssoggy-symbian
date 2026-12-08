// What's still missing on the computer before music can play.
import QtQuick 1.1

Rectangle {
    id: notice
    property Item store

    property variant setup: store ? store.setup : ({})
    property string phoneStatus: store ? store.phone.status : ""
    property string link: setup && setup.link ? setup.link : ""
    property string step
    step: {
        if (!store || !store.connected) return "";
        if (!setup.client_id) return "Add your Spotify app’s Client ID.";
        if (!setup.signed_in) return "Sign in with Spotify.";
        if (phoneStatus === "missing") return "Install librespot so this phone can play music (see the README).";
        if (phoneStatus === "needs_login" || phoneStatus === "error")
            return "Approve playback (step 3) so music can play on this phone.";
        return "";
    }

    width: parent ? parent.width - 2 * platformStyle.paddingLarge : 340
    height: visible ? column.height + 2 * platformStyle.paddingLarge : 0
    visible: step !== ""
    radius: 8
    color: "#1f2f24"
    border.color: "#1db954"

    Column {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: platformStyle.paddingLarge
        spacing: 6

        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            color: "#1db954"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
            font.bold: true
            text: notice.link !== "" ? "One more step" : "Finish setting up on your computer"
        }

        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: notice.step + (notice.link !== ""
                    ? "\nGo to " + notice.link.replace(/^https?:[\/]{2}/, "")
                      + " on a computer or another phone. Signed out there? Settings → Sign in on a computer gives you a code."
                    : "\nOpen http://127.0.0.1:8800/setup on the relay’s computer.")
        }
    }
}
