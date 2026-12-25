// Now Playing's backdrop: a dark gradient, the cover's colour mesh fading
// from song to song, and the shade over it. Split out of NowPlayingPage (S9).
import QtQuick 1.1

Item {
    id: root
    // The mesh image URL (store.mesh(...)), or "" for none.
    property string meshSource: ""
    property bool lite: false

    // Soft dark backdrop
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#2e2e2e" }
            GradientStop { position: 0.6; color: "#121212" }
            GradientStop { position: 1; color: "#000000" }
        }
    }

    // The cover's colours behind everything: a mesh the relay averages out of
    // the cover (BitChord's ArtworkMeshBackdrop), made at this page's size so
    // the N8 doesn't have to scale it. A new song's mesh fades in over the
    // last one rather than cutting through black.
    Item {
        id: backdrop
        anchors.fill: parent
        property string want: root.meshSource
        property bool aOnTop: true
        property int fadeMs: root.lite ? 0 : 900   // MESH_FADE_MS; Lite mode cuts

        function arrived(img) {
            if (img.wanted !== want || img.status !== Image.Ready)
                return;
            aOnTop = img === meshA;
        }

        onWantChanged: {
            if (want === "")
                return;
            var next = aOnTop ? meshB : meshA;
            next.wanted = want;
            next.source = want;
            arrived(next);   // already cached: no status change will come
        }

        Image {
            id: meshA
            property string wanted: ""
            anchors.fill: parent
            asynchronous: true
            fillMode: Image.Stretch
            opacity: backdrop.aOnTop && status === Image.Ready ? 1 : 0
            onStatusChanged: backdrop.arrived(meshA)
            Behavior on opacity { enabled: !root.lite; NumberAnimation { duration: backdrop.fadeMs } }
        }

        Image {
            id: meshB
            property string wanted: ""
            anchors.fill: parent
            asynchronous: true
            fillMode: Image.Stretch
            opacity: !backdrop.aOnTop && status === Image.Ready ? 1 : 0
            onStatusChanged: backdrop.arrived(meshB)
            Behavior on opacity { enabled: !root.lite; NumberAnimation { duration: backdrop.fadeMs } }
        }
    }

    // The shade over it, deepening towards the controls (BitChord's
    // FullArtworkScrim, a little darker at the foot for white text).
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#57000000" }
            GradientStop { position: 0.55; color: "#7a000000" }
            GradientStop { position: 1; color: "#b8000000" }
        }
    }
}
