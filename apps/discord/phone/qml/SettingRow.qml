import QtQuick 1.1
import com.nokia.symbian 1.1

// A settings row: a title, and under it an optional line saying what it does. The row grows
// with the hint instead of cutting it off.
ListItem {
    id: row
    property string title: ""
    property string hint: ""
    property color titleColor: platformStyle.colorNormalLight

    width: parent ? parent.width : 0
    height: Math.max(64, lines.height + 2 * platformStyle.paddingLarge)

    Column {
        id: lines
        anchors {
            left: row.paddingItem.left; right: row.paddingItem.right; verticalCenter: parent.verticalCenter
            rightMargin: row.subItemIndicator ? platformStyle.graphicSizeSmall : 0
        }
        ListItemText { role: "Title"; width: parent.width; text: row.title; color: row.titleColor }
        ListItemText {
            role: "SubTitle"; width: parent.width; text: row.hint
            visible: row.hint !== ""
            wrapMode: Text.Wrap
        }
    }
}
