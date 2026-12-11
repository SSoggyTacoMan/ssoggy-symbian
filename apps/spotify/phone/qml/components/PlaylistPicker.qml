// "Add to playlist": pick one of your playlists, or make a new one.
//
// Spotify only lets Symspot change playlists you made or collaborate on,
// so only those are listed. pick(uri, name) opens it for one song.
//
// A box at the top finds a playlist by name: every word you type, in any
// order, case and accents ignored (BitChord's PlaylistFilter.kt).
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

    // Every playlist you can add to, and the ones the filter lets through
    // (with "New playlist…" always first).
    ListModel { id: everything }
    ListModel { id: lists }

    function pick(songUri, name) {
        uri = songUri;
        songName = name || "";
        everything.clear();
        filterField.text = "";
        refilter();
        load(0);
        dialog.open();
    }

    function refilter() {
        var q = filterField.text;
        var blank = q.replace(/\s+/g, "") === "";
        lists.clear();
        lists.append({id: "", name: blank ? "New playlist…" : "New playlist “" + q + "”…"});
        for (var i = 0; i < everything.count; ++i) {
            var row = everything.get(i);
            if (Util.matchesWords(row.name, q))
                lists.append({id: row.id, name: row.name});
        }
    }

    function choose(index) {
        if (index < 0 || index >= lists.count)
            return;
        var row = lists.get(index);
        dialog.close();
        if (row.id === "") {
            var q = filterField.text.replace(/^\s+|\s+$/g, "");
            nameField.text = q !== "" ? q : picker.songName;
            nameDialog.open();
        } else {
            picker.addTo(row.id, row.name, picker.uri, picker.songName);
        }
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
                    everything.append({id: items[i].id, name: items[i].name || "Untitled"});
            }
            picker.refilter();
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

    CommonDialog {
        platformInverted: skin.light
        id: dialog
        titleText: "Add to playlist"
        buttonTexts: ["Cancel"]

        content: Column {
            width: parent.width
            spacing: platformStyle.paddingSmall

            Item { width: 1; height: platformStyle.paddingSmall }

            TextField {
                platformInverted: skin.light
                id: filterField
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                placeholderText: "Find a playlist"
                onTextChanged: picker.refilter()
            }

            ListView {
                id: choices
                width: parent.width
                // Room for about five rows; more scroll.
                height: Math.min(lists.count, 5) * 56
                clip: true
                model: lists

                delegate: ListItem {
                    platformInverted: skin.light
                    height: 56
                    ListItemText {
                        platformInverted: skin.light
                        anchors.left: parent.paddingItem.left
                        anchors.right: parent.paddingItem.right
                        anchors.verticalCenter: parent.verticalCenter
                        role: "Title"
                        elide: Text.ElideRight
                        color: model.id === "" ? skin.accent : skin.text
                        text: model.name
                    }
                    onClicked: picker.choose(index)
                }
            }

            Text {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                visible: lists.count === 1 && filterField.text !== "" && !picker.loading
                wrapMode: Text.WordWrap
                color: skin.textDim
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: "No playlist has all of those words."
            }
        }
    }

    QueryDialog {
        platformInverted: skin.light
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
        platformInverted: skin.light
        id: nameDialog
        titleText: "New playlist"
        buttonTexts: ["Create", "Cancel"]

        content: Item {
            width: parent.width
            height: nameField.height + 2 * platformStyle.paddingLarge

            TextField {
                platformInverted: skin.light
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
