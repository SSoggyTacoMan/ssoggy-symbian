import QtQuick 1.1
import com.nokia.symbian 1.1

ToolBarLayout {
    ToolButton {
        platformInverted: ui.light
        iconSource: "toolbar-back"
        onClicked: app.goBack()
    }
}
