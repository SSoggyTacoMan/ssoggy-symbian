// Long-press menu for a song: queue it, like it, put it in a playlist (or
// take it out of the one you're looking at), go to its album or artist.
//
// An Item holding the menu and its dialogs side by side: a ContextMenu puts
// its own children inside the menu, which is no place for a dialog.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/relay.js" as Relay

Item {
    id: menu
    property Item store
    property variant entry: ({})
    property bool saved: false
    // Set by a page showing one of your own playlists: offers "Remove".
    property string playlistId: ""
    property string playlistName: ""
    // Now Playing adds "Sleep timer…" at the end (the page owns the picker).
    property bool showSleep: false

    // A song was taken out of `playlistId`, or a playlist changed.
    signal removed(string uri)
    signal playlistChanged(string changedId)
    signal sleepRequested()

    function show(e) {
        entry = {
            uri: e.uri, name: e.name, kind: e.kind,
            album: e.album || "", album_id: e.album_id || "",
            artists: e.artists || "", artist_id: e.artist_id || "", img: e.img || ""
        };
        saved = false;
        contextMenu.open();
        var uri = e.uri;
        Relay.get("/v1/saved?uris=" + encodeURIComponent(uri), function (err, body) {
            if (!err && body && body.saved && menu.entry.uri === uri)
                menu.saved = !!body.saved[uri];
        });
    }

    property bool isSong: entry.uri !== undefined
                          && (entry.uri.indexOf("spotify:track:") === 0 || entry.uri.indexOf("spotify:episode:") === 0)

    ContextMenu {
        platformInverted: skin.light
        id: contextMenu

        MenuLayout {
            MenuItem {
                platformInverted: skin.light
                text: "Add to queue"
                onClicked: {
                    var name = menu.entry.name;
                    Relay.command("queue", {uri: menu.entry.uri}, function (err) {
                        if (!err)
                            menu.store.notice("“" + name + "” added to the queue");
                    });
                }
            }
            MenuItem {
                platformInverted: skin.light
                text: menu.saved ? "Remove from Liked Songs" : "Save to Liked Songs"
                onClicked: {
                    var on = !menu.saved;
                    Relay.command("save", {uri: menu.entry.uri, "on": on}, function (err) {
                        if (!err)
                            menu.store.toast(on ? "Added to Liked Songs" : "Removed from Liked Songs");
                    });
                }
            }
            MenuItem {
                platformInverted: skin.light
                text: "Add to playlist…"
                visible: menu.isSong
                onClicked: picker.pick(menu.entry.uri, menu.entry.name)
            }
            MenuItem {
                platformInverted: skin.light
                text: "Remove from this playlist"
                visible: menu.isSong && menu.playlistId !== ""
                onClicked: removeDialog.open()
            }
            MenuItem {
                platformInverted: skin.light
                text: "Go to album"
                visible: menu.entry.album_id !== undefined && menu.entry.album_id !== ""
                onClicked: menu.store.open({kind: "album", uri: "spotify:album:" + menu.entry.album_id,
                                            name: menu.entry.album, img: menu.entry.img})
            }
            MenuItem {
                platformInverted: skin.light
                text: "Go to artist"
                visible: menu.entry.artist_id !== undefined && menu.entry.artist_id !== ""
                onClicked: menu.store.open({kind: "artist", uri: "spotify:artist:" + menu.entry.artist_id,
                                            name: menu.entry.artists, img: ""})
            }
            MenuItem {
                platformInverted: skin.light
                text: menu.store && menu.store.sleep ? "Sleep timer (on)…" : "Sleep timer…"
                visible: menu.showSleep
                onClicked: menu.sleepRequested()
            }
        }
    }

    PlaylistPicker {
        id: picker
        store: menu.store
        onChanged: menu.playlistChanged(changedId)
    }

    QueryDialog {
        platformInverted: skin.light
        id: removeDialog
        titleText: "Remove from playlist?"
        message: "“" + (menu.entry.name || "") + "” will be taken out of "
                 + (menu.playlistName !== "" ? menu.playlistName : "this playlist") + "."
        acceptButtonText: "Remove"
        rejectButtonText: "Cancel"
        onAccepted: {
            var uri = menu.entry.uri;
            var name = menu.entry.name;
            Relay.command("playlist_remove", {playlist: menu.playlistId, uri: uri}, function (err) {
                if (err)
                    return;
                menu.store.toast("Removed “" + name + "”");
                menu.removed(uri);
            });
        }
    }
}
