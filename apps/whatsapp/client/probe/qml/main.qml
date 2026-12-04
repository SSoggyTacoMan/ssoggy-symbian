// Belle Chat device probe. Plain QtQuick 1.0 so it runs even if
// Symbian Components are missing; Components.qml is loaded separately to test them.
import QtQuick 1.0

Rectangle {
    id: root
    width: 360; height: 640
    color: "black"

    property string tlsResult: "testing…"
    property string httpResult: "testing…"

    function line(label, value) { return label + ": " + value }

    function testHttps() {
        var xhr = new XMLHttpRequest()
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE) return
            if (xhr.status === 200) {
                try {
                    var j = JSON.parse(xhr.responseText)
                    tlsResult = j.tls_version + " (rating: " + j.rating + ")"
                } catch (e) {
                    tlsResult = "got 200 but bad JSON"
                }
            } else {
                tlsResult = "FAILED (status " + xhr.status + ")"
            }
        }
        xhr.open("GET", "https://www.howsmyssl.com/a/check")
        xhr.send()
    }

    function testHttp() {
        var xhr = new XMLHttpRequest()
        xhr.onreadystatechange = function() {
            if (xhr.readyState !== XMLHttpRequest.DONE) return
            httpResult = xhr.status === 200 ? "OK" : "FAILED (status " + xhr.status + ")"
        }
        xhr.open("GET", "http://neverssl.com/")
        xhr.send()
    }

    Component.onCompleted: { testHttp(); testHttps() }

    Column {
        anchors { fill: parent; margins: 16 }
        spacing: 12

        Text { text: "Belle Chat probe"; color: "#25d366"; font.pixelSize: 28; font.bold: true }
        Text { text: line("Qt runtime", qtRuntime); color: "white"; font.pixelSize: 20 }
        Text { text: line("Qt built against", qtBuild); color: "white"; font.pixelSize: 20 }
        Text { text: line("Symbian / S60 enum", symbianVersion + " / " + s60Version); color: "white"; font.pixelSize: 20 }
        Text { text: line("SSL available", sslSupported ? "yes" : "no"); color: "white"; font.pixelSize: 20 }
        Text { text: line("Plain HTTP", httpResult); color: "white"; font.pixelSize: 20; wrapMode: Text.Wrap; width: parent.width }
        Text { text: line("HTTPS / TLS", tlsResult); color: "white"; font.pixelSize: 20; wrapMode: Text.Wrap; width: parent.width }
        Text {
            text: line("Symbian Components 1.1", comps.status === Loader.Ready ? "yes" :
                       comps.status === Loader.Error ? "MISSING" : "loading…")
            color: "white"; font.pixelSize: 20
        }
        Loader { id: comps; source: "Components.qml" }

        Rectangle {
            width: parent.width; height: 56; radius: 8; color: "#333333"
            Text { anchors.centerIn: parent; text: "Run again"; color: "white"; font.pixelSize: 22 }
            MouseArea {
                anchors.fill: parent
                onClicked: { tlsResult = "testing…"; httpResult = "testing…"; testHttp(); testHttps() }
            }
        }
        Text {
            text: "Screenshot this screen and send it back."
            color: "#999999"; font.pixelSize: 16; wrapMode: Text.Wrap; width: parent.width
        }
    }
}
