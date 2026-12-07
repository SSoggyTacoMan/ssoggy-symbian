.pragma library
// The play queue for music files on the phone (see Store.qml).
//
// Kept here rather than in a QML property: a property holding a list is
// copied on every read, and a library can have thousands of songs.

var songs = [];      // what plays, in order (shuffled when shuffle is on)
var original = [];   // the order they came in, to go back to without shuffle
var index = -1;      // the song playing now
var added = 0;       // songs put "next" with Add to queue, after `index`

function set(list, start) {
    songs = list.slice(0);
    original = list.slice(0);
    index = start;
    added = 0;
}

function clear() {
    songs = [];
    original = [];
    index = -1;
    added = 0;
}

function current() {
    return index >= 0 && index < songs.length ? songs[index] : null;
}

function at(i) {
    return i >= 0 && i < songs.length ? songs[i] : null;
}

function count() {
    return songs.length;
}

// Shuffle what's after the song playing now; it stays where it is.
function shuffle() {
    var cur = current();
    var rest = [];
    for (var i = 0; i < songs.length; ++i) {
        if (i !== index)
            rest.push(songs[i]);
    }
    for (var j = rest.length - 1; j > 0; --j) {
        var k = Math.floor(Math.random() * (j + 1));
        var t = rest[j];
        rest[j] = rest[k];
        rest[k] = t;
    }
    songs = cur ? [cur].concat(rest) : rest;
    index = cur ? 0 : -1;
    added = 0;
}

// Back to the original order, still on the same song.
function unshuffle() {
    var cur = current();
    songs = original.slice(0);
    index = -1;
    for (var i = 0; cur && i < songs.length; ++i) {
        if (songs[i].uri === cur.uri) {
            index = i;
            break;
        }
    }
    if (index < 0 && songs.length)
        index = 0;
    added = 0;
}

// Add to queue: after the current song and anything added before it.
function enqueue(song) {
    var at = Math.min(songs.length, index + 1 + added);
    songs.splice(at, 0, song);
    original.push(song);
    added += 1;
}

// Move to song `i`, keeping track of how many added songs are still ahead.
function go(i) {
    if (i === index + 1)
        added = Math.max(0, added - 1);
    else
        added = 0;
    index = i;
}
