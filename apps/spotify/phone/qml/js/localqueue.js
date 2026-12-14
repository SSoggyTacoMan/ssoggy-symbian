.pragma library
// The play queue for music files on the phone (see Store.qml).
//
// Kept here rather than in a QML property: a property holding a list is
// copied on every read, and a library can have thousands of songs.

var songs = [];      // what plays, in order (shuffled when shuffle is on)
var original = [];   // the order they came in, to go back to without shuffle
var index = -1;      // the song playing now
var added = 0;       // songs put "next" with Add to queue, after `index`

// Both lists are held in JS memory, so a whole-library queue would double a huge list in a
// 64 MB heap. 500 songs is hours of playback; longer queues keep their head.
var MAX_QUEUE = 500;

function set(list, start) {
    var capped = list.length > MAX_QUEUE ? list.slice(0, MAX_QUEUE) : list;
    songs = capped.slice(0);
    original = capped.slice(0);
    index = Math.max(0, Math.min(start, songs.length - 1));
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

function shuffled(list) {
    for (var j = list.length - 1; j > 0; --j) {
        var k = Math.floor(Math.random() * (j + 1));
        var t = list[j];
        list[j] = list[k];
        list[k] = t;
    }
    return list;
}

// Songs put "next" with Add to queue that haven't played yet.
function pending() {
    return songs.slice(index + 1, index + 1 + added);
}

// Shuffle the songs still to come. What has played stays before the song
// playing now, and songs added with Add to queue stay next, in order.
function shuffle() {
    if (index < 0) {
        songs = shuffled(songs.slice(0));
        added = 0;
        return;
    }
    var head = songs.slice(0, index + 1 + added);
    songs = head.concat(shuffled(songs.slice(index + 1 + added)));
}

// When playback starts with shuffle on: the chosen song first, then the
// whole list in random order (nothing has played yet).
function shuffleFromStart() {
    var cur = current();
    var rest = [];
    for (var i = 0; i < songs.length; ++i) {
        if (i !== index)
            rest.push(songs[i]);
    }
    songs = cur ? [cur].concat(shuffled(rest)) : shuffled(rest);
    index = cur ? 0 : -1;
    added = 0;
}

// Back to the original order, still on the same song (the same entry, not
// just the same file: a song can be in the queue twice), with songs added
// with Add to queue still next.
function unshuffle() {
    var cur = current();
    var next = pending();
    songs = [];
    for (var i = 0; i < original.length; ++i) {
        if (next.indexOf(original[i]) < 0)
            songs.push(original[i]);
    }
    index = cur ? songs.indexOf(cur) : -1;
    if (index < 0 && songs.length)
        index = 0;
    added = next.length;
    songs.splice.apply(songs, [index + 1, 0].concat(next));
}

// Add to queue: after the current song and anything added before it. In
// the original order it goes after the same entry, so turning shuffle off
// keeps it there.
function enqueue(song) {
    var at = Math.min(songs.length, index + 1 + added);
    var before = at > 0 ? songs[at - 1] : null;
    songs.splice(at, 0, song);
    var o = before ? original.indexOf(before) : -1;
    original.splice(o + 1, 0, song);
    added += 1;
}

// The queue position of the entry with this uri: `hint` if it is still
// there, else the nearest one after the song playing now; -1 if none.
function find(uri, hint) {
    if (hint >= 0 && hint < songs.length && songs[hint].uri === uri)
        return hint;
    for (var i = index + 1; i < songs.length; ++i) {
        if (songs[i].uri === uri)
            return i;
    }
    return -1;
}

// Move to song `i`, keeping track of how many added songs are still ahead.
function go(i) {
    if (i === index + 1)
        added = Math.max(0, added - 1);
    else
        added = 0;
    index = i;
}
