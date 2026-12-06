.pragma library
// Belle's touch feedback (the short buzz Nokia's own apps give on a tap).
//
// The effects live in components/Haptic.qml, which main.qml loads with a
// Loader: it needs Qt Mobility's feedback module, and a phone without it
// should still run everything else, just without the buzz.

var effects = null;

function attach(item) {
    effects = item;
}

// kind: "tap" (buttons), "light" (rows, sliders), "confirm" (a swipe that
// did something), "long" (long press).
function play(kind) {
    if (effects)
        effects.play(kind || "tap");
}
