// Long-press menu for a song: queue it, like it, go to its album or artist.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/relay.js" as Relay

ContextMenu {
    id: menu
    property Item store
    property variant entry: ({})
    property bool saved: false

    function show(e) {
        entry = {
            uri: e.uri, name: e.name, kind: e.kind,
            album: e.album || "", album_id: e.album_id || "",
            artists: e.artists || "", artist_id: e.artist_id || "", img: e.img || ""
        };
        saved = false;
        open();
        var uri = e.uri;
        Relay.get("/v1/saved?uris=" + encodeURIComponent(uri), function (err, body) {
            if (!err && body && body.saved && menu.entry.uri === uri)
                menu.saved = !!body.saved[uri];
        });
    }

    MenuLayout {
        MenuItem {
            text: "Add to queue"
            onClicked: {
                var name = menu.entry.name;
                Relay.command("queue", {uri: menu.entry.uri}, function (err) {
                    if (!err)
                        menu.store.toast("“" + name + "” added to the queue");
                });
            }
        }
        MenuItem {
            text: menu.saved ? "Remove from Liked Songs" : "Save to Liked Songs"
            onClicked: {
                var on = !menu.saved;
                Relay.command("save", {uri: menu.entry.uri, on: on}, function (err) {
                    if (!err)
                        menu.store.toast(on ? "Added to Liked Songs" : "Removed from Liked Songs");
                });
            }
        }
        MenuItem {
            text: "Go to album"
            visible: menu.entry.album_id !== undefined && menu.entry.album_id !== ""
            onClicked: menu.store.open({kind: "album", uri: "spotify:album:" + menu.entry.album_id,
                                        name: menu.entry.album, img: menu.entry.img})
        }
        MenuItem {
            text: "Go to artist"
            visible: menu.entry.artist_id !== undefined && menu.entry.artist_id !== ""
            onClicked: menu.store.open({kind: "artist", uri: "spotify:artist:" + menu.entry.artist_id,
                                        name: menu.entry.artists, img: ""})
        }
    }
}
