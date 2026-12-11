.pragma library
// The Phone test page's one-screen summary: a few short lines the owner can
// photograph and copy into docs/HARDWARE.md. Pure functions (Node-tested in
// phone/tools/test_phonetest.js). Only what the phone measured: whether a
// row passes is the owner's call, never this code's.

function pad2(n) {
    return n < 10 ? "0" + n : "" + n;
}

function minutesText(seconds) {
    var s = Math.max(0, Math.round(seconds || 0));
    return Math.floor(s / 60) + ":" + pad2(s % 60);
}

function tlsLine(tls) {
    if (!tls)
        return "HTTPS: not tested";
    if (tls.error)
        return "HTTPS: failed (" + tls.error + ")";
    return "HTTPS: " + (tls.protocol || "?") + " " + (tls.cipher || "") + (tls.ms !== undefined ? " " + tls.ms + " ms" : "");
}

function median(list) {
    if (!list || !list.length)
        return null;
    var sorted = list.slice(0).sort(function (a, b) { return a - b; });
    var mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid] : Math.round((sorted[mid - 1] + sorted[mid]) / 2);
}

function runLine(run) {
    var line = (run.fmt || "?").toUpperCase() + " " + minutesText(run.played_s) + " of " + (run.minutes || "?") + " min"
            + ", " + (run.stalls || 0) + " stalls";
    if (run.underruns !== null && run.underruns !== undefined)
        line += ", " + run.underruns + " underruns";
    var skip = median(run.skips_ms);
    if (skip !== null)
        line += ", skip " + skip + " ms";
    if (run.end && run.end !== "finished")
        line += " (" + run.end + ")";
    return line;
}

function keysLine(keys) {
    if (!keys)
        return "Keys: not tested";
    if (!keys.available)
        return "Keys: not available in this build";
    return "Keys: vol+ " + (keys.volume_up || 0) + ", vol- " + (keys.volume_down || 0) + ", play " + (keys.play_pause || 0)
            + ", next " + (keys.next || 0) + ", prev " + (keys.previous || 0);
}

function frameLine(frames) {
    if (!frames || !frames.samples)
        return "Frames: not measured";
    return "Frames: " + frames.avg_fps + " fps average, worst " + frames.worst_ms + " ms ("
            + (frames.lite ? "Lite mode" : "full motion") + ")";
}

// The relay's GET /v1/status (S5) as short lines; "not checked" before.
function relayLines(status) {
    if (!status)
        return ["Relay: not checked"];
    if (status.error)
        return ["Relay: " + status.error];
    var c = status.canary || {};
    var tools = status.tools || {};
    var q = status.quota || {};
    var lines = ["Relay " + (status.version || "?") + " · player " + (c.librespot || "?")
                 + (c.detail ? " (" + c.detail + ")" : "")];
    lines.push("librespot: " + (tools.librespot || "missing") + " · ffmpeg: " + (tools.ffmpeg ? "yes" : "no"));
    var limited = q.last_limited_ms ? "last limited " + new Date(q.last_limited_ms).toString().substr(16, 5)
                  + (q.last_limited_reason === "QUOTA_EXCEEDED" ? " (quota used up)" : "") : "never limited";
    lines.push("Spotify: " + (q.web_api_calls || 0) + " calls · " + limited);
    if (status.disk_free_mb !== null && status.disk_free_mb !== undefined)
        lines.push("Relay disk free: " + status.disk_free_mb + " MB");
    return lines;
}

// report: what PhoneTestPage.report() returns.
function summaryLines(report) {
    var lines = ["Symspot " + (report.app || "?") + " · Qt " + (report.qt || "?") + " · SSL " + (report.ssl ? "yes" : "no")];
    lines.push(tlsLine(report.tls));
    var runs = report.audio || [];
    if (!runs.length)
        lines.push("Sound: not tested");
    for (var i = Math.max(0, runs.length - 3); i < runs.length; i++)
        lines.push(runLine(runs[i]));
    lines.push(keysLine(report.keys));
    lines.push(frameLine(report.frames));
    if (report.relay_status)
        lines.push(relayLines(report.relay_status)[0]);
    return lines;
}
