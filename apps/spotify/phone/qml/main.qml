// M0 hello page: proves the phone can load QML from the relay and call its API.
// Loaded by the C++ shell from http://<relay>:8800/qml/main.qml during development.
import QtQuick 1.1
import com.nokia.symbian 1.1

PageStackWindow {
    id: window
    showStatusBar: true
    showToolBar: true
    initialPage: helloPage

    Page {
        id: helloPage
        tools: ToolBarLayout {
            ToolButton {
                iconSource: "toolbar-refresh"
                onClicked: helloPage.ping()
            }
        }

        property string status: "Tap refresh to ping the relay"

        function ping() {
            status = "Pinging…"
            var started = new Date().getTime()
            var xhr = new XMLHttpRequest()
            xhr.onreadystatechange = function() {
                if (xhr.readyState !== XMLHttpRequest.DONE) return
                if (xhr.status === 200) {
                    var body = JSON.parse(xhr.responseText)
                    status = "Relay " + body.version + " answered in "
                            + (new Date().getTime() - started) + " ms"
                } else {
                    status = "No answer from the relay (HTTP " + xhr.status + ")"
                }
            }
            xhr.open("GET", Qt.resolvedUrl("../v1/health"))
            xhr.send()
        }

        Column {
            anchors.centerIn: parent
            spacing: platformStyle.paddingLarge
            width: parent.width - 2 * platformStyle.paddingLarge

            Label {
                text: "Symspot"
                font.pixelSize: platformStyle.fontSizeLarge * 1.6
                color: "#1DB954"
                anchors.horizontalCenter: parent.horizontalCenter
            }
            Label {
                text: helloPage.status
                width: parent.width
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
            }
        }

        Component.onCompleted: ping()
    }
}
