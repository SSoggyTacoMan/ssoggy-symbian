.pragma library
// Small pure helpers shared by every screen (Qt Quick 1.1: ES5 only).

function pad2(n) {
    return n < 10 ? "0" + n : "" + n;
}

// 83500 -> "1:23"; 3723000 -> "1:02:03"
function formatTime(ms) {
    if (!ms || ms < 0)
        ms = 0;
    var s = Math.floor(ms / 1000);
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    s = s % 60;
    return h > 0 ? h + ":" + pad2(m) + ":" + pad2(s) : m + ":" + pad2(s);
}

// 47 tracks, 2 h 13 min
function formatDuration(ms) {
    var min = Math.round(ms / 60000);
    if (min < 60)
        return min + " min";
    return Math.floor(min / 60) + " h " + (min % 60) + " min";
}

function plural(n, one, many) {
    return n + " " + (n === 1 ? one : many);
}

function greeting(date) {
    var h = (date || new Date()).getHours();
    if (h < 5) return "Good night";
    if (h < 12) return "Good morning";
    if (h < 18) return "Good afternoon";
    return "Good evening";
}

// The relay's resized-cover URL for a Spotify image URL.
function coverUrl(base, url, size) {
    if (!base || !url)
        return "";
    return base + "/v1/img?s=" + (size || 200) + "&u=" + encodeURIComponent(url);
}

function idFromUri(uri) {
    var parts = (uri || "").split(":");
    return parts[parts.length - 1];
}


// Where a song's lyrics came from, for people (relay lyrics.py, wordlyrics.py).
function lyricsSource(name) {
    var labels = {lrclib: "LRCLIB", betterlyrics: "BetterLyrics", binilyrics: "BiniLyrics", lyricsplus: "LyricsPlus"};
    return labels.hasOwnProperty(name) ? labels[name] : name || "";
}

// Settings' line about scrobbling, from GET /v1/scrobble/status ("" = nothing connected).
function scrobbleLine(services) {
    var names = {listenbrainz: "ListenBrainz", lastfm: "Last.fm"}, out = [];
    for (var i = 0; i < (services || []).length; ++i) {
        var s = services[i], name = names[s.name] || s.name;
        if (s.rejected)
            out.push(name + " stopped accepting " + s.user + ". Connect it again on the setup page.");
        else if (s.user)
            out.push("Songs are added to " + name + " as " + s.user
                     + (s.waiting ? " (" + plural(s.waiting, "song", "songs") + " waiting)" : "") + ".");
    }
    return out.join("\n");
}

// `list` with item `i` moved one place up; a copy, since QML hands out copies anyway.
function movedUp(list, i) {
    var out = [];
    for (var k = 0; k < list.length; ++k)
        out.push(list[k]);
    if (i > 0 && i < out.length)
        out.splice(i - 1, 2, out[i], out[i - 1]);
    return out;
}

// Human text for an error code from the relay.
function errorText(code, message) {
    switch (code) {
    case "no_device": return "Nothing is playing. Pick a device, or play on this phone.";
    case "premium_required": return "Spotify Premium is needed for this.";
    case "not_signed_in": return "Sign in on your computer's Symspot setup page.";
    case "rate_limited": return "Spotify asked us to slow down. Try again in a moment.";
    case "phone_offline": return "The phone player isn't running on your computer yet.";
    case "unpaired": return "This phone isn't paired any more.";
    case "network": return "Can't reach the relay. Check the connection and try again.";
    case "cert_changed": return "The relay's certificate changed. Unpair and pair again if you expected that.";
    case "not_allowed": return "Spotify doesn't allow that here.";
    case "not_in_queue": return "That song isn't coming up any more.";
    case "needs_new_sign_in": return "To edit playlists, sign in with Spotify again on the setup site.";
    default: return message || "Something went wrong. Try again.";
    }
}

// "A1B2C3D4E5F6..." (40 hex digits) -> "A1B2 C3D4 E5F6 7890", as the relay's
// setup page shows it.
function shortFp(fp) {
    var s = (fp || "").replace(/[^0-9A-Fa-f]/g, "").toUpperCase().substr(0, 16);
    return s.replace(/(....)(?=.)/g, "$1 ");
}

// 10.x, 172.16-31.x, 192.168.x, 169.254.x: addresses that only exist on a LAN.
function isPrivateHost(host) {
    var m = /^(\d+)\.(\d+)\.\d+\.\d+$/.exec(host || "");
    if (!m)
        return false;
    // A leading zero is ambiguous (some parsers read it as octal), so e.g.
    // 0127.0.0.1 is not safely loopback and 010.0.0.1 is not safely 10.x.
    if ((m[1].length > 1 && m[1].charAt(0) === "0")
            || (m[2].length > 1 && m[2].charAt(0) === "0"))
        return false;
    var a = parseInt(m[1], 10), b = parseInt(m[2], 10);
    return a === 10 || a === 127 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 169 && b === 254);
}

function hostOf(url) {
    var m = /^[a-z]+:[\/]{2}([^:\/]+)/.exec(url || "");
    return m ? m[1] : "";
}

// Lower case with accents dropped, so "Beyoncé" is found by "beyonce".
// ES5 has no String.normalize, so the common Latin letters are mapped by hand.
var FOLDS = [
    [/[àáâãäåāą]/g, "a"], [/[çćč]/g, "c"], [/[ďđ]/g, "d"], [/[èéêëēėęě]/g, "e"],
    [/[ìíîïīį]/g, "i"], [/[ł]/g, "l"], [/[ñńň]/g, "n"], [/[òóôõöøō]/g, "o"],
    [/[řŕ]/g, "r"], [/[śšş]/g, "s"], [/[ťţ]/g, "t"], [/[ùúûüūůű]/g, "u"],
    [/[ýÿ]/g, "y"], [/[źżž]/g, "z"], [/ß/g, "ss"], [/æ/g, "ae"], [/œ/g, "oe"]
];

function fold(text) {
    var out = ("" + (text || "")).toLowerCase();
    for (var i = 0; i < FOLDS.length; ++i)
        out = out.replace(FOLDS[i][0], FOLDS[i][1]);
    return out;
}

// Does `name` hold every word of `query`, in any order, ignoring case and
// accents? A blank query matches everything. From BitChord (GPL-3.0)
// `PlaylistFilter.kt` (filterPlaylists); see NOTICE.md.
function matchesWords(name, query) {
    var words = fold(query).split(/\s+/);
    var title = fold(name);
    for (var i = 0; i < words.length; ++i) {
        if (words[i] !== "" && title.indexOf(words[i]) < 0)
            return false;
    }
    return true;
}

// 12345 -> "12,345" (the Replay's big minutes figure).
function groupThousands(n) {
    var s = "" + Math.max(0, Math.floor(n || 0));
    var out = "";
    while (s.length > 3) {
        out = "," + s.slice(s.length - 3) + out;
        s = s.slice(0, s.length - 3);
    }
    return s + out;
}

// The line under a Replay row: "12 plays · 40 min" (under a minute: plays only).
function replayLine(plays, listenedMs) {
    var line = plural(plays || 0, "play", "plays");
    var min = Math.round((listenedMs || 0) / 60000);
    return min > 0 ? line + " · " + formatDuration(listenedMs) : line;
}
