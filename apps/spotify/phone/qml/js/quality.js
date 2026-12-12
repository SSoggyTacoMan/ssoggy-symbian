.pragma library
// Streaming quality on the phone (quality plan S3): which stream to ask the
// relay for. Mirrors relay/symspot_relay/quality.py (resolve), with the
// phone's own limits on top. Pure functions, Node-tested in
// phone/tools/test_quality.js.
//
//   auto: PCM on the home WLAN, MP3 160 kbit/s over the internet
//   high: PCM on the WLAN, MP3 320 over the internet
//   low:  MP3 128 everywhere (AAC waits for its N8 row: not verified on N8)

var QUALITIES = ["auto", "high", "low"];
var LABELS = {auto: "Auto", high: "High", low: "Low"};
var PCM_KBPS = 1411;

// Buffer presets for the relay (POST /v1/quality): lead and drop-after, in seconds.
var BUFFERS = {
    wlan: {lead_s: 2.0, max_behind_s: 8.0},
    mobile: {lead_s: 4.0, max_behind_s: 15.0}
};

function mbPerHour(kbps) {
    return Math.round(kbps * 3600 / 8 / 1000);
}

// quality: one of QUALITIES. remote: the relay is reached over the internet.
// pcmBuilt: this build has the PCM player. mp3Allowed: the MP3 player can reach
// the relay (over HTTPS it needs the local proxy).
function choose(quality, remote, pcmBuilt, mp3Allowed) {
    var fmt = "pcm", kbps = PCM_KBPS;
    if (quality === "low") {
        fmt = "mp3"; kbps = 128;
    } else if (remote) {
        fmt = "mp3"; kbps = quality === "high" ? 320 : 160;
    }
    if (fmt === "pcm" && !pcmBuilt) {
        fmt = "mp3"; kbps = 160;
    }
    if (fmt === "mp3" && !mp3Allowed) {
        fmt = "pcm"; kbps = PCM_KBPS;
    }
    return {fmt: fmt, kbps: kbps, mbPerHour: mbPerHour(kbps)};
}

function describe(choice) {
    var what = choice.fmt === "pcm" ? "CD-quality PCM" : choice.kbps + " kbit/s MP3";
    return what + ", about " + choice.mbPerHour + " MB per hour.";
}

// The setting before qualities existed was audio/format: "pcm" or "mp3".
function fromOldFormat(saved, oldFormat) {
    if (QUALITIES.indexOf(saved) >= 0)
        return saved;
    return oldFormat === "mp3" ? "low" : "auto";
}
