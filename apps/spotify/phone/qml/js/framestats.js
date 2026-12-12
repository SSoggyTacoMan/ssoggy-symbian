.pragma library
// Frame meter arithmetic (quality plan S4, BitChord D2's "can the N8 slide a
// full page at 30 fps?"). FrameMeter.qml records the time of each tick of a
// 16 ms Timer while an animation runs; a busy UI thread delivers ticks late,
// so the gaps say how smooth the frame was. Pure, Node-tested in
// phone/tools/test_framestats.js. Desktop numbers mean nothing: only the N8's.

// times: tick times in ms (Date.getTime()), ascending. lite: Lite mode on.
function summarize(times, lite) {
    var n = times ? times.length : 0;
    if (n < 2)
        return {samples: n, avg_fps: 0, worst_ms: 0, slow_frames: 0, lite: !!lite};
    var worst = 0, slow = 0;
    for (var i = 1; i < n; i++) {
        var gap = times[i] - times[i - 1];
        if (gap > worst)
            worst = gap;
        if (gap > 50)          // below 20 fps for that frame: the kill-list threshold
            slow++;
    }
    var span = times[n - 1] - times[0];
    var fps = span > 0 ? Math.round((n - 1) * 10000 / span) / 10 : 0;
    return {samples: n, avg_fps: fps, worst_ms: worst, slow_frames: slow, lite: !!lite};
}

// One plain line for the page.
function verdictText(stats) {
    if (!stats || stats.samples < 2)
        return "Not measured yet.";
    return stats.avg_fps + " fps on average, slowest frame " + stats.worst_ms + " ms, "
            + stats.slow_frames + " frames under 20 fps (" + (stats.lite ? "Lite mode" : "full motion") + ").";
}
