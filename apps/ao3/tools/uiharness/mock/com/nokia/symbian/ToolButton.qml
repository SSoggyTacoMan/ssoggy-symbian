import QtQuick 2.15
// Belle toolbar button stand-in: PNG icons as on the phone, platform icons as glyphs.
Item {
    id: b
    property url iconSource: ""   // url, as on Belle: relative paths resolve where they are set
    property string text: ""
    property bool flat: true
    property bool checkable: false
    property bool checked: false
    property bool platformInverted: false
    signal clicked
    // Belle widens a text button to its label.
    width: label.visible && b.text !== "" ? Math.max(60, label.implicitWidth + 16) : 60; height: 52
    property string src: String(iconSource)
    property bool isFile: src.indexOf(".png") >= 0 || src.indexOf(".svg") >= 0
    property string glyphName: src.split("/").pop()
    property var glyphs: ({"toolbar-back": "←", "toolbar-menu": "☰", "toolbar-refresh": "⟳",
                           "toolbar-settings": "⚙", "toolbar-add": "+", "toolbar-search": "⌕"})
    Rectangle { anchors.centerIn: parent; width: 52; height: 44; radius: 6; color: ma.pressed ? (b.platformInverted ? "#CFCFCF" : "#3A3A3A") : "transparent" }
    Image { visible: b.isFile; anchors.centerIn: parent; width: 40; height: 40; source: b.isFile ? b.iconSource : ""; smooth: true }
    Text { id: label; visible: !b.isFile; anchors.centerIn: parent; text: b.text !== "" ? b.text : (b.glyphs[b.glyphName] || "?")
           color: b.platformInverted ? "#222" : "#E6E6E6"; font.pixelSize: 26 }
    MouseArea { id: ma; anchors.fill: parent; enabled: b.enabled; onClicked: b.clicked() }
}
