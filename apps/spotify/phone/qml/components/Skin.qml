// Symspot's own colours, dark (the default) and light. main.qml makes one of
// these as `skin`; every page and component reads it from there, so flipping
// Settings → Light theme repaints at once. Belle's own parts (buttons, menus,
// lists, toolbar) follow with `platformInverted: skin.light`.
//
// Now Playing and Replay stay dark in both: their text sits on cover art.
import QtQuick 1.1

QtObject {
    property bool light: false

    // Text and page
    property color text: light ? "#121212" : platformStyle.colorNormalLight
    property color textDim: light ? "#5a5a5a" : platformStyle.colorNormalMid
    property color bg: light ? "#f1f1f1" : "#000000"

    // Spotify green and the status colours, darker on light so they stay readable
    property color accent: light ? "#117a37" : "#1db954"
    property color error: light ? "#b3261e" : "#e57373"
    property color warning: light ? "#8a5300" : "#ffb74d"
    property color saved: light ? "#8a5a00" : "#e8a33d"

    // Surfaces
    property color surface: light ? "#ffffff" : "#262626"          // mini player, tiles
    property color surfacePressed: light ? "#dcdcdc" : "#3a3a3a"
    property color surfaceHere: light ? "#e2f1e7" : "#1f2b24"      // mini player, playing here
    property color notice: light ? "#e2f1e7" : "#1f2f24"           // setup notice
    property color card: light ? "#ffffff" : "#1b1b1b"
    property color cardLine: light ? "#d0d0d0" : "#333333"
    property color placeholder: light ? "#dedede" : "#282828"      // cover not loaded yet
    property color skeleton: light ? "#dadada" : "#2a2a2a"
    property color skeletonDim: light ? "#e2e2e2" : "#222222"

    // See-through layers: white over dark, black over light
    property color hairline: light ? "#1f000000" : "#14ffffff"
    property color press: light ? "#1f000000" : "#33ffffff"
    property color chip: light ? "#14000000" : "#26ffffff"

    // A toolbar or row icon: the _lt PNGs are the dark-ink twins for light.
    // The path is relative to components/ and pages/.
    function icon(name) {
        return "../images/" + name + (light ? "_lt" : "") + ".png";
    }
}
