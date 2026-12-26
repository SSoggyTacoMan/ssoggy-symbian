import QtQuick 1.1

// Every colour and size of the app; pages use it as `ui`. Colours mean something: accent is now, chosen or
// tappable, bad is a test or a fail, warn is changed or old, good is done. The rest is grey.
QtObject {
    property bool light: false

    property color page: light ? "#F1F3F7" : "#0C0E11"
    property color card: light ? "#FFFFFF" : "#191C21"
    property color quiet: light ? "#E9EDF4" : "#121418"      // a break between lessons
    property color raised: light ? "#E4E8EF" : "#292D34"
    property color pressed: light ? "#D9DFE9" : "#31363F"
    property color line: light ? "#E3E7EE" : "#292D34"
    property color text: light ? "#14171C" : "#F1F3F6"
    property color sub: light ? "#5B6472" : "#A5ADB9"
    property color faint: light ? "#8A93A1" : "#727B88"

    property color accent: light ? "#1F55C4" : "#9CBCFF"
    property color accentFill: light ? "#DBE6FF" : "#22335A"
    property color solid: light ? "#1F55C4" : "#9CBCFF"
    property color ink: light ? "#FFFFFF" : "#0B1B3D"
    property color bad: light ? "#B3261E" : "#FF9A90"
    property color badFill: light ? "#FBE0DE" : "#4A2224"
    property color warn: light ? "#8A5600" : "#F6C667"
    property color warnFill: light ? "#FFEBC8" : "#3E3115"
    property color good: light ? "#1B7340" : "#82D8A6"
    property color goodFill: light ? "#D9F2E2" : "#1B3A29"

    // Two left edges: cards and titles at margin, what is inside a card at margin + pad.
    property int margin: 12
    property int pad: 14
    property int gap: 8
    property int radius: 12
    property int touch: 44

    // Belle's own texts are 16 to 22 px; smaller than 14 can't be read on 3.5 inch.
    property int tiny: 14
    property int small: 15
    property int body: 17
    property int strong: 18
    property int title: 22
    property int large: 26
    property int huge: 52

    property string link: light ? "#1F55C4" : "#9CBCFF"     // the accent, as text for markup
    property color shade: "#000000"                         // laid thinly over a pressed button

    function tone(name) {
        return name === "bad" ? bad : (name === "warn" ? warn : (name === "good" ? good : (name === "accent" ? accent : sub)));
    }
    function fill(name) {
        return name === "bad" ? badFill : (name === "warn" ? warnFill : (name === "good" ? goodFill
               : (name === "accent" ? accentFill : raised)));
    }
}
