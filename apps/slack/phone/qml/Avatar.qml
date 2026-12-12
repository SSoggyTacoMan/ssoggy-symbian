// A round avatar from the relay (corners pre-baked black, so no clip or mask here), with a
// coloured initials disc while it loads and an optional presence dot cut into the corner.
import QtQuick 1.1
import "js/theme.js" as T

Item {
    id: av
    property string source: ""         // a full URL (client.avatarUrl / mediaUrl)
    property string name: ""
    property string uid: ""
    property int size: T.avatar
    property string presence: ""       // "active" | "away" | ""
    property bool square: false        // workspace tiles and app icons: rounded squares
    property string corners: ""        // "aubergine" | "mention" | "raised": the row's tint, so the
                                       // relay's black-baked corners don't show on it
    // A square avatar (an app with no icon) still gets the round letter picture, baked onto black.
    property bool roundPic: /\/avatar\?|shape=circle|symbslack\/l\/|symbslack\/m\/\d+\/c\//.test(source)

    width: size; height: size

    Rectangle {
        anchors.fill: parent
        radius: av.square && !av.roundPic ? Math.round(av.size / 4.5) : av.size / 2
        color: T.colorFor(av.uid !== "" ? av.uid : av.name)
        smooth: true
        visible: img.status !== Image.Ready
        Text {
            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: T.initials(av.name)
            color: "white"
            font.pixelSize: Math.round(av.size * 0.4)
            font.bold: true
        }
    }
    Image {
        id: img
        anchors.fill: parent
        source: av.source
        sourceSize.width: av.size; sourceSize.height: av.size
        asynchronous: true
        smooth: false
    }
    Image {
        // Hides the relay's black-baked corners on a tinted row, and on every row in the light theme.
        visible: source !== "" && (!av.square || av.roundPic) && img.status === Image.Ready
        anchors.fill: parent
        source: T.cornerMask(av.corners)
        sourceSize.width: av.size; sourceSize.height: av.size
        asynchronous: true
        smooth: true
    }
    Image {
        visible: av.presence === "active" || av.presence === "away"
        x: av.size - width + 3; y: av.size - height + 3
        width: Math.max(12, Math.round(av.size * 0.36)); height: width
        sourceSize.width: width; sourceSize.height: height
        source: av.presence === "active" ? T.icon("presence-active") : T.icon("presence-away")
        smooth: true
    }
}
