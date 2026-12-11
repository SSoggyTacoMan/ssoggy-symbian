import QtQuick 2.15
Item {
    id: g
    property Item currentTab: null
    Component.onCompleted: {
        for (var i = 0; i < children.length; i++) children[i].anchors.fill = g;
        if (!currentTab && children.length) currentTab = children[0];
    }
    onCurrentTabChanged: { for (var i = 0; i < children.length; i++) children[i].visible = (children[i] === currentTab) }
}
