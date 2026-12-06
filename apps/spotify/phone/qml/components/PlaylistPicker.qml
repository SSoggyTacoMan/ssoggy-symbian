// "Add to playlist": pick one of your playlists, or make a new one.
//
// Spotify only lets Symspot change playlists you made or collaborate on,
// so only those are listed. pick(uri, name) opens it for one song.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/relay.js" as Relay
import "../js/util.js" as Util

Item {
    id: picker
    property Item store
    property string uri: ""
    property string songName: ""
    property bool loading: false

    // Tell pages showing that playlist to load it again.
    signal changed(string changedId)

    ListModel { id: lists }

    function pick(songUri, name) {
        uri = songUri;
        songName = name || "";
        lists.clear();
        lists.append({id: "", name: "New playlist…"});
        load(0);
        dialog.open();
    }

    // Up to 200 playlists, 50 at a time.
    function load(offset) {
        loading = true;
        Relay.get("/v1/playlists?offset=" + offset, function (err, body) {
            if (err || !body) {
                loading = false;
                if (err && err.code !== "unpaired")
                    picker.store.reportError(err.code, err.message);
                return;
            }
            var items = body.items || [];
            for (var i = 0; i < items.length; ++i) {
                if (items[i].mine)
                    lists.append({id: items[i].id, name: items[i].name || "Untitled"});
            }
            if (body.next !== null && body.next !== undefined && body.next < 200)
                load(body.next);
            else
                loading = false;
        });
    }

    function addTo(id, name, songUri, song) {
        Relay.command("playlist_add", {playlist: id, uri: songUri}, function (err) {
            if (err)
                return;   // relay.js has shown why
            picker.store.toast("Added" + (song ? " “" + song + "”" : "") + " to " + name);
            picker.changed(id);
        });
    }

    function create(name) {
        var title = name.replace(/^\s+|\s+$/g, "");
        if (title === "")
            return;
        var songUri = uri;
        var song = songName;
        Relay.command("playlist_create", {name: title, uri: songUri}, function (err, body) {
            if (err)
                return;
            if (body && body.playlist && body.playlist.id) {
                picker.changed(body.playlist.id);
                if (body.add_error) {
                    retryDialog.playlistId = body.playlist.id;
                    retryDialog.playlistName = title;
                    retryDialog.songUri = songUri;
                    retryDialog.song = song;
                    var code = body.add_error.code;
                    retryDialog.message = "Made the playlist “" + title + "”. "
                        + ((code === "network" || code === "spotify_error")
                           ? "Couldn't confirm the song was added. Check the playlist before retrying."
                           : Util.errorText(code, body.add_error.message));
                    retryDialog.open();
                    return;
                }
            }
            picker.store.toast("Made the playlist “" + title + "”");
        });
    }

    SelectionDialog {
        id: dialog
        titleText: "Add to playlist"
        model: lists

        delegate: MenuItem {
            text: model.name
            onClicked: {
                dialog.selectedIndex = index;
                dialog.accept();
            }
        }

        onAccepted: {
            if (selectedIndex < 0 || selectedIndex >= lists.count)
                return;
            var row = lists.get(selectedIndex);
            if (row.id === "") {
                nameField.text = picker.songName;
                nameDialog.open();
            } else {
                picker.addTo(row.id, row.name, picker.uri, picker.songName);
            }
        }
    }

    QueryDialog {
        id: retryDialog
        property string playlistId: ""
        property string playlistName: ""
        property string songUri: ""
        property string song: ""
        titleText: "Retry adding the song?"
        acceptButtonText: "Retry"
        rejectButtonText: "Cancel"
        onAccepted: picker.addTo(playlistId, playlistName, songUri, song)
    }

    CommonDialog {
        id: nameDialog
        titleText: "New playlist"
        buttonTexts: ["Create", "Cancel"]

        content: Item {
            width: parent.width
            height: nameField.height + 2 * platformStyle.paddingLarge

            TextField {
                id: nameField
                anchors.verticalCenter: parent.verticalCenter
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                placeholderText: "Playlist name"
                maximumLength: 100
            }
        }

        onButtonClicked: {
            if (index === 0)
                picker.create(nameField.text);
        }
    }
}
