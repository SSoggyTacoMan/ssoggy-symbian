// Where Now Playing puts its cover and its column (Qt Quick 1.1: ES5 only).
//
// Portrait: one centred column, the cover in a slot inside it. Landscape
// (Belle's Music player): the cover a square on the left, the column to its
// right. With the lyrics full screen ("chrome gone"), the cover box grows to
// leave only the tap band at the bottom free.
//
// One small function per bound property, so each QML binding keeps its own
// dependencies and none of them reads a value it helps to decide. Plain
// arithmetic with no QML in it, so phone/tools/test_nowplayinglayout.js can
// check it under Node.
//
// No `.pragma library`, unlike the other files here: that line isn't
// JavaScript, and without it Node can require() this file as it is instead
// of evaluating its text. Nothing here keeps state, so each page importing
// its own copy costs nothing. The export at the end only runs under Node.

// Space round the cover in landscape.
var MARGIN = 20;
// Between the cover and the column in landscape; the column's own side
// margin in either orientation.
var GAP = 24;
var MAX_ART = 300;
var MIN_ART = 120;
// The column's width in portrait (360 less two GAPs), which the transport
// controls are laid out for: landscape never gives them less.
var MIN_COLUMN = 312;

function isLandscape(w, h) {
    return w > h;
}

// The square cover in landscape: the page's height less the margins, never
// more than half the width or MAX_ART, and small enough that the column to
// its right keeps MIN_COLUMN.
function landscapeArt(w, h) {
    return Math.max(MIN_ART, Math.min(h - 2 * MARGIN, w / 2 - 2 * MARGIN, MAX_ART,
                                      w - MARGIN - 2 * GAP - MIN_COLUMN));
}

// The tap band that brings the controls back, and the progress hairline's
// height above the page's foot inside it.
function bandHeight(w, h) {
    return isLandscape(w, h) ? 60 : 110;
}

function hairlineMargin(w, h) {
    return isLandscape(w, h) ? 20 : 34;
}

// The column's left margin: in landscape it starts right of the cover.
function columnLeftMargin(w, h) {
    return isLandscape(w, h) ? MARGIN + landscapeArt(w, h) + GAP : GAP;
}

function columnSpacing(w, h) {
    return isLandscape(w, h) ? 6 : 12;
}

// The cover box. In portrait it sits over its slot in the column: colX, colY
// and colWidth are the column's, slotY the slot's place in it.
function artWidth(w, h, chromeGone, colWidth) {
    if (!isLandscape(w, h))
        return colWidth;
    return chromeGone ? w - 2 * MARGIN : landscapeArt(w, h);
}

// ownWidth is artWidth()'s answer: in portrait the cover is as tall as it is
// wide, short of what the text, bar, controls and volume need.
function artHeight(w, h, chromeGone, ownWidth) {
    if (isLandscape(w, h))
        return chromeGone ? h - bandHeight(w, h) - MARGIN : landscapeArt(w, h);
    if (chromeGone)
        return h - 150;
    return Math.max(150, Math.min(ownWidth, 290, h - 310));
}

function artX(w, h, colX) {
    return isLandscape(w, h) ? MARGIN : colX;
}

function artY(w, h, chromeGone, colY, slotY, ownHeight) {
    if (!isLandscape(w, h))
        return colY + slotY;
    return chromeGone ? MARGIN : (h - ownHeight) / 2;
}

if (typeof module !== "undefined" && module.exports) {
    module.exports = {
        MARGIN: MARGIN, GAP: GAP, MAX_ART: MAX_ART, MIN_ART: MIN_ART, MIN_COLUMN: MIN_COLUMN,
        isLandscape: isLandscape, landscapeArt: landscapeArt,
        bandHeight: bandHeight, hairlineMargin: hairlineMargin,
        columnLeftMargin: columnLeftMargin, columnSpacing: columnSpacing,
        artWidth: artWidth, artHeight: artHeight, artX: artX, artY: artY
    };
}
