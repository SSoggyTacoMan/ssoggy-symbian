// The relay's certificate trust dialog (relay mode). Shown when the relay presents a
// certificate this phone has no pin for yet ("new") or a different one than the pin
// ("changed"): host, certificate CN/issuer, and the SHA-256 fingerprint in groups of 4.
// Trust stores the pin (the request that showed the dialog already failed; the next
// one — the retry or the long-poll — then passes). Cancel leaves the pin unset: every
// request to that relay keeps failing. Pattern after Symnok/SimpleJabber-Symbian (MIT).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/util.js" as U

Item {
    id: dlg
    property string infoJson: ""   // nativeApi.pendingCertInfo(): {host,port,cn,issuer,sha256,problem}
    signal trusted()
    signal cancelled()
    anchors.fill: parent
    visible: false
    z: 4000

    function open() {
        dlg.infoJson = nativeApi.pendingCertInfo();
        if (dlg.infoJson === "") return;   // nothing pending: stay closed
        dlg.visible = true;
    }
    function close() { dlg.visible = false }

    // The fields of infoJson, as plain strings (parsed once per open).
    function info() {
        try { return JSON.parse(dlg.infoJson) || {}; } catch (e) { return {}; }
    }
    function fingerprint() { return U.groupHex((info() || {}).sha256 || "", 4); }
    function problemText() {
        var p = (info() || {}).problem;
        return p === "changed"
            ? "This relay's certificate is different from the one this phone pinned. If you set the relay up again, trust the new one. If you didn't, don't trust it: someone may be intercepting your connection."
            : "This phone hasn't connected to this relay before. Check the fingerprint with whoever runs it, then trust it.";
    }

    function accept() {
        nativeApi.trustPendingCert();
        close();
        trusted();
    }
    function reject() {
        close();
        cancelled();
    }

    Rectangle { anchors.fill: parent; color: "#AA000000" }
    Rectangle {
        anchors.centerIn: parent
        width: parent.width - 32
        height: col.height + 24
        color: "#2B2B2B"; radius: 6
        Column {
            id: col
            x: 12; y: 12
            width: parent.width - 24
            spacing: 10
            Text {
                textFormat: Text.PlainText
                width: parent.width
                text: (dlg.info() || {}).problem === "changed" ? "Relay certificate changed" : "Trust this relay?"
                color: "white"; font.pixelSize: 22; font.bold: true
            }
            Text {
                textFormat: Text.PlainText
                width: parent.width; wrapMode: Text.Wrap
                text: dlg.problemText()
                color: "#DDD"; font.pixelSize: 17
            }
            Text {
                textFormat: Text.PlainText
                width: parent.width; wrapMode: Text.WrapAnywhere
                text: (dlg.info() || {}).host + ":" + (dlg.info() || {}).port
                color: "#A6A6A6"; font.pixelSize: 16
            }
            Text {
                textFormat: Text.PlainText
                width: parent.width; wrapMode: Text.Wrap
                text: "Certificate: " + ((dlg.info() || {}).cn || "?") + "\nIssued by: " + ((dlg.info() || {}).issuer || "?")
                color: "#A6A6A6"; font.pixelSize: 16
            }
            Text {
                textFormat: Text.PlainText
                width: parent.width; wrapMode: Text.WrapAnywhere
                text: "SHA-256: " + dlg.fingerprint()
                color: "white"; font.pixelSize: 16; font.family: "monospace"
            }
            Row {
                spacing: 12
                Button { width: 140; text: "Trust"; onClicked: dlg.accept() }
                Button { width: 140; text: "Cancel"; onClicked: dlg.reject() }
            }
        }
    }
}
