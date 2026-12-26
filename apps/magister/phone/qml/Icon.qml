import QtQuick 1.1

// One of icons/*.png (tools/icons.py) in the colour of the theme.
Image {
    property string name: ""
    property bool accent: false
    width: 24
    height: 24
    source: name === "" ? "" : "icons/" + name + "-" + (accent ? (ui.light ? "b" : "a") : (ui.light ? "k" : "w")) + ".png"
}
