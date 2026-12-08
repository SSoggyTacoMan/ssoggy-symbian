.pragma library
// The lyric playhead (Qt Quick 1.1: ES5 only).
//
// Ported from BitChord (GPL-3.0, https://github.com/kushagrasinghx/BitChord):
// sharedUi/.../ui/player/LyricClock.kt and LyricFocus.kt. See NOTICE.md.
//
// A clock that runs on its own frames and is *steered* by the relay's
// readings rather than set by them. Three rules, each the answer to a way
// this has gone wrong before:
//
//  1. A reading is dated by when it was taken, not when it was seen. The
//     relay stamps every position with `at_ms`; a reading that sat in a
//     long-poll for a while is compared with where the song was *then*.
//  2. Nothing but an announced jump moves the words backwards. The relay's
//     epoch (bumped on every skip and seek) plus the song's uri is the
//     announcement. A reading that disagrees without one is held back until
//     the next confirms it, and a confirmed gap behind the words is absorbed
//     by running slower: never by stopping and never by reversing.
//  3. Readings steer, they don't set. The newest reading, carried forward at
//     the learned playback rate, is where the song is; the words close the
//     gap to it by running up to MAX_SLEW faster or MAX_SLOW slower.
//
// All times are milliseconds on the phone's clock (Date.getTime()).
// Plain arithmetic with no QML in it, so phone/tools/test_lyricclock.js can
// drive it frame by frame under Node.

// A dated reading this far off where the song should be is not noise.
var OUTLIER_MS = 250;
// Extra allowance per ms between readings, for a rate not known exactly, and
// a wider one until it has been measured at all.
var RATE_SLACK = 0.2;
var UNSETTLED_RATE_SLACK = 0.75;
// Readings refused in a row before the next is taken whatever it says.
var MAX_REJECTIONS = 2;
// The rate is measured across readings at least MIN_RATE_SPAN_MS and at most
// RATE_WINDOW_MS apart.
var MIN_RATE_SPAN_MS = 900;
var RATE_WINDOW_MS = 4000;
var HISTORY = 16;
// Before then, a rough step from each pair at least this far apart.
var MIN_PAIR_SPAN_MS = 300;
var PAIR_LEARNING = 0.5;
var MIN_RATE = 0.25;
var MAX_RATE = 4.0;
// The gap closes with a time constant of CORRECTION_MS, capped at MAX_SLEW
// faster and MAX_SLOW slower.
var CORRECTION_MS = 600;
var MAX_SLEW = 0.25;
var MAX_SLOW = 0.5;
// Behind by this much, the words catch up over GLIDE_MS rather than by running fast.
var GLIDE_FROM_MS = 300;
var GLIDE_MS = 260;
// An announced jump further than this is taken at once rather than rolled through.
var GLIDE_MAX_MS = 2000;
// A confirmed gap this wide either way is another part of the song.
var LOST_MS = 3000;

function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
}

function smoothstep(fraction) {
    var t = clamp(fraction, 0, 1);
    return t * t * (3 - 2 * t);
}

function LyricClock(startMs) {
    // Where the lyrics are drawn, in song milliseconds.
    this.displayedMs = startMs || 0;
    this.lastNowMs = NaN;
    // The newest reading seen, to tell a new one from the same one again.
    this.lastReportMs = null;
    this.lastSampledAtMs = NaN;
    // When playback was last seen stopped.
    this.heldAtMs = -Infinity;
    this.heldDiscontinuity = null;
    this.lastDiscontinuity = null;
    this.jumpPending = false;
    // The newest reading believed: where the song was, and when.
    this.anchorAtMs = NaN;
    this.anchorMs = 0;
    // The playback rate, learned from how far the song moves between readings.
    this.rate = 1.0;
    this.historyAt = [];
    this.historyMs = [];
    this.rateSettled = false;
    // A reading that disagreed with the anchor, kept until the next one says
    // whether the song really moved or the reading was wrong.
    this.suspectAtMs = NaN;
    this.suspectMs = 0;
    this.rejections = 0;
    this.glideStartMs = NaN;
    this.glideOffsetMs = 0;
    this.correctionGlide = false;
}

// Forget the run so far: frames stopped arriving (paused, or the lyrics went
// off screen) and the next frame starts a new one.
LyricClock.prototype.restart = function () {
    this.lastNowMs = NaN;
    this.jumpPending = false;
    this.glideStartMs = NaN;
    this.clearSuspect();
};

// Playback is not moving as of nowMs. preserveDisplay freezes what is shown;
// otherwise the display settles on positionMs outright.
LyricClock.prototype.hold = function (positionMs, nowMs, discontinuity, preserveDisplay) {
    if (discontinuity === undefined)
        discontinuity = this.lastDiscontinuity;
    this.restart();
    if (!preserveDisplay)
        this.displayedMs = positionMs;
    this.heldAtMs = nowMs;
    this.heldDiscontinuity = discontinuity;
};

// Returns the display position for a stopped reading, or null for a running
// one (which frame() then handles).
LyricClock.prototype.observe = function (reading, nowMs, active) {
    if (active === undefined)
        active = true;
    if (reading.isPlaying) {
        if (active)
            return null;
        this.restart();
        this.displayedMs = reading.positionMs;
        this.heldAtMs = -Infinity;
        this.heldDiscontinuity = null;
    } else {
        var held = this.heldDiscontinuity !== null ? this.heldDiscontinuity : this.lastDiscontinuity;
        this.hold(reading.positionMs, nowMs, reading.discontinuity,
                  active && held === reading.discontinuity);
    }
    return Math.floor(this.displayedMs);
};

// Advance to the frame at nowMs and return where the lyrics should be drawn.
// reading: {positionMs, sampledAtMs (NaN if unknown), discontinuity, isPlaying}
LyricClock.prototype.frame = function (nowMs, reading) {
    var stopped = this.observe(reading, nowMs, true);
    if (stopped !== null)
        return stopped;
    return this.frameAt(nowMs, reading.positionMs, reading.sampledAtMs, reading.discontinuity);
};

LyricClock.prototype.frameAt = function (nowMs, reportedMs, sampledAtMs, discontinuity) {
    var firstOfRun = isNaN(this.lastNowMs);
    if (discontinuity !== this.lastDiscontinuity) {
        if (this.lastDiscontinuity !== null && !firstOfRun)
            this.jumpPending = true;
        this.lastDiscontinuity = discontinuity;
    }
    var isNew = reportedMs !== this.lastReportMs
                || (!isNaN(sampledAtMs) && sampledAtMs !== this.lastSampledAtMs);
    this.lastReportMs = reportedMs;
    this.lastSampledAtMs = sampledAtMs;

    if (firstOfRun) {
        this.lastNowMs = nowMs;
        var resuming = this.heldDiscontinuity === discontinuity;
        this.heldDiscontinuity = null;
        // Taken while playback stood still, it is where the song still is
        // now. Taken while playing, the song has moved on since by exactly
        // how long ago that was.
        var takenAt = isNaN(sampledAtMs) || sampledAtMs <= this.heldAtMs
                      ? nowMs : Math.min(sampledAtMs, nowMs);
        this.anchor(takenAt, reportedMs, false);
        var target = this.targetAt(nowMs);
        // A resume estimate can be behind the stopped position without a
        // seek: keep the held display and let steering close the gap.
        if (!resuming || target >= this.displayedMs)
            this.displayedMs = target;
        return Math.floor(this.displayedMs);
    }

    // Carried up to this frame on what was known before it, and only then
    // corrected by anything new.
    var dt = Math.max(0, nowMs - this.lastNowMs);
    this.lastNowMs = nowMs;
    this.advance(nowMs, dt);

    if (isNew) {
        // A stamp from the future is a clock a hair off; one from before the
        // anchor is out of order and says nothing the anchor does not.
        var at = isNaN(sampledAtMs) ? nowMs : Math.min(sampledAtMs, nowMs);
        var previousTarget = this.targetAt(nowMs);
        if (at >= this.anchorAtMs || this.jumpPending)
            this.take(nowMs, at, reportedMs);
        if (this.correctionGlide && !isNaN(this.glideStartMs) && this.targetAt(nowMs) < previousTarget) {
            // An automatic forward glide's offset belongs to its old target;
            // a lower anchor would pull the next frame back.
            this.glideStartMs = NaN;
        }
    }
    return Math.floor(this.displayedMs);
};

// Folds one new reading in, or holds it back if it disagrees with the song so far.
LyricClock.prototype.take = function (nowMs, takenAt, reportedMs) {
    if (this.jumpPending) {
        // The reading the jump was announced with: where the song landed.
        this.jumpPending = false;
        this.clearSuspect();
        this.anchor(takenAt, reportedMs, false);
        this.jumpTo(nowMs);
        return;
    }
    var elapsed = takenAt - this.anchorAtMs;
    if (Math.abs(reportedMs - (this.anchorMs + elapsed * this.rate)) <= this.tolerance(elapsed)) {
        this.clearSuspect();
        this.anchor(takenAt, reportedMs, true);
        return;
    }
    // Off with nothing announced. One reading like that is a bad reading; a
    // second agreeing with it is the song somewhere else; and a run of them
    // means the picture so far is what is wrong.
    var sinceSuspect = takenAt - this.suspectAtMs;
    var agrees = !isNaN(this.suspectAtMs) && sinceSuspect >= 0
                 && Math.abs(reportedMs - (this.suspectMs + sinceSuspect * this.rate)) <= this.tolerance(sinceSuspect);
    this.rejections++;
    if (agrees) {
        var firstAt = this.suspectAtMs;
        var first = this.suspectMs;
        this.clearSuspect();
        this.anchor(firstAt, first, false);
        this.anchor(takenAt, reportedMs, true);
    } else if (this.rejections > MAX_REJECTIONS) {
        this.clearSuspect();
        this.anchor(takenAt, reportedMs, false);
        // From here advance() closes the gap: still never backwards.
    } else {
        this.suspectAtMs = takenAt;
        this.suspectMs = reportedMs;
    }
};

LyricClock.prototype.tolerance = function (elapsedMs) {
    return OUTLIER_MS + Math.abs(elapsedMs) * (this.rateSettled ? RATE_SLACK : UNSETTLED_RATE_SLACK);
};

// Believes a reading. continues says it carries on from the one before (no
// jump between them), so the two can measure the rate.
LyricClock.prototype.anchor = function (atMs, positionMs, continues) {
    this.anchorAtMs = atMs;
    this.anchorMs = positionMs;
    if (!continues) {
        this.historyAt = [];
        this.historyMs = [];
    }
    if (this.historyAt.length === HISTORY) {
        this.historyAt.shift();
        this.historyMs.shift();
    }
    this.historyAt.push(atMs);
    this.historyMs.push(positionMs);
    this.learnRate();
};

// The rate, measured from the oldest reading within RATE_WINDOW_MS to the
// newest: across seconds the relay's jitter is a fraction of a percent.
LyricClock.prototype.learnRate = function () {
    var at = this.historyAt, ms = this.historyMs;
    var newest = at.length - 1;
    if (newest < 1)
        return;
    var oldest = 0;
    while (oldest < newest && at[newest] - at[oldest] > RATE_WINDOW_MS)
        oldest++;
    var span = at[newest] - at[oldest];
    if (span >= MIN_RATE_SPAN_MS) {
        this.rate = clamp((ms[newest] - ms[oldest]) / span, MIN_RATE, MAX_RATE);
        this.rateSettled = true;
        return;
    }
    // Not enough of a stretch yet: a rough step from the last two.
    var pairSpan = at[newest] - at[newest - 1];
    if (!this.rateSettled && pairSpan >= MIN_PAIR_SPAN_MS) {
        var measured = clamp((ms[newest] - ms[newest - 1]) / pairSpan, MIN_RATE, MAX_RATE);
        this.rate += (measured - this.rate) * PAIR_LEARNING;
    }
};

LyricClock.prototype.clearSuspect = function () {
    this.suspectAtMs = NaN;
    this.rejections = 0;
};

LyricClock.prototype.advance = function (nowMs, dt) {
    var target = this.targetAt(nowMs);
    var step = dt * this.rate;
    var error = target - (this.displayedMs + step);
    if (!isNaN(this.glideStartMs)) {
        var progress = (nowMs - this.glideStartMs) / GLIDE_MS;
        if (progress >= 1) {
            this.displayedMs = target;
            this.glideStartMs = NaN;
        } else {
            // The offset eases out while the target keeps moving.
            this.displayedMs = target + this.glideOffsetMs * (1 - smoothstep(progress));
        }
    } else if (error <= -LOST_MS || error >= LOST_MS) {
        // Confirmed, unannounced and far: somewhere else entirely.
        this.displayedMs = target;
    } else if (error >= GLIDE_FROM_MS) {
        this.startGlide(nowMs - dt, this.displayedMs - (target - step), true);
        this.displayedMs = target + this.glideOffsetMs * (1 - smoothstep(dt / GLIDE_MS));
    } else {
        // Behind runs fast, ahead runs slow, and slow is floored well above
        // zero so the words never stop to wait.
        var closing = error * (dt / (dt + CORRECTION_MS));
        this.displayedMs += step + clamp(closing, -MAX_SLOW * step, MAX_SLEW * step);
    }
};

// An announced jump: rolled to over GLIDE_MS when near, taken at once when not.
LyricClock.prototype.jumpTo = function (nowMs) {
    var offset = this.displayedMs - this.targetAt(nowMs);
    if (Math.abs(offset) > GLIDE_MAX_MS) {
        this.displayedMs = this.targetAt(nowMs);
        this.glideStartMs = NaN;
    } else {
        this.startGlide(nowMs, offset, false);
    }
};

LyricClock.prototype.startGlide = function (startMs, offsetMs, correction) {
    this.glideStartMs = startMs;
    this.glideOffsetMs = offsetMs;
    this.correctionGlide = correction;
};

// Where the song is at atMs: the newest reading believed, carried forward.
LyricClock.prototype.targetAt = function (atMs) {
    return this.anchorMs + (atMs - this.anchorAtMs) * this.rate;
};

function create(startMs) {
    return new LyricClock(startMs);
}

// --- lines ---------------------------------------------------------------------

// The line being sung at ms: the last one whose stamp has passed, or -1
// before the first. Lines are sorted by `t`; binary search, since this runs
// on every frame.
function currentIndex(lines, ms) {
    var lo = 0, hi = lines.length - 1, found = -1;
    while (lo <= hi) {
        var mid = (lo + hi) >> 1;
        if (lines[mid].t <= ms) {
            found = mid;
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    return found;
}

// How long before a line lands the list starts moving to it (and how long the
// move takes): the run-up from the line before, bounded to 350-500 ms
// (PlayerLyrics.kt scrollLead; line-synced lyrics have no end times, so the
// run-up is the whole slot).
var SCROLL_LEAD_MIN_MS = 350;
var SCROLL_LEAD_MAX_MS = 500;

function scrollLead(lines, index) {
    if (index < 0 || index + 1 >= lines.length)
        return SCROLL_LEAD_MIN_MS;
    return clamp(lines[index + 1].t - lines[index].t, SCROLL_LEAD_MIN_MS, SCROLL_LEAD_MAX_MS);
}
