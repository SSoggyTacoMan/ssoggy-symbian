.pragma library
// Lite mode for components that have no Store (quality plan S4).
//
// The Store keeps the setting and calls setLite() at start and on change;
// components read `lite` when they are created, so a change shows on the
// screens opened next. Now Playing reads Store.lite and follows at once.
// Default on until the owner's frame numbers say otherwise (docs/PERFORMANCE.md).

var lite = true;

function setLite(on) {
    lite = !!on;
}

// A setting read back from QSettings may be a bool, a string or a number.
function parseFlag(value, fallback) {
    if (value === undefined || value === null || value === "")
        return fallback;
    if (value === true || value === false)
        return value;
    var s = String(value).toLowerCase();
    return !(s === "false" || s === "0" || s === "off" || s === "no");
}
