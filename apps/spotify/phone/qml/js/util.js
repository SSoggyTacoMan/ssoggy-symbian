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

function kindFromUri(uri) {
    var parts = (uri || "").split(":");
    return parts.length > 1 ? parts[1] : "";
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
    case "network": return "Can't reach your computer. Is it on the same WLAN?";
    case "not_allowed": return "Spotify doesn't allow that here.";
    default: return message || "Something went wrong. Try again.";
    }
}
