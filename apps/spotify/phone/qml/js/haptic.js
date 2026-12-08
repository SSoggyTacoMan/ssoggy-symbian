.pragma library
// Belle's touch feedback (the short buzz Nokia's own apps give on a tap).
//
// The effects live in components/Haptic.qml, which main.qml loads with a
// Loader: it needs Qt Mobility's feedback module, and a phone without it
// should still run everything else, just without the buzz.
//
// The names say what a touch *meant*, not how it feels, so each control
// asks for its meaning and Haptic.qml picks the closest Belle effect.
// Ported from BitChord (GPL-3.0) `Haptics.kt`; see NOTICE.md.
//
//   tick       a light step: a row armed for a swipe, a slider notch
//   tap        a plain button press
//   select     a choice made: a swipe that did something, a menu pick
//   toggleOn   a switch turned on (shuffle, repeat, like)
//   toggleOff  a switch turned off, or something removed
//   skipNext   next song
//   skipPrev   previous song
//   resume     play
//   pause      pause
//   expand     something opened by a long press, a dialog or menu

var effects = null;

// Old names, kept so nothing breaks while callers move over.
var aliases = {light: "tick", confirm: "select", "long": "expand"};

function attach(item) {
    effects = item;
}

function play(kind) {
    if (!effects)
        return;
    kind = kind || "tap";
    effects.play(aliases[kind] || kind);
}
