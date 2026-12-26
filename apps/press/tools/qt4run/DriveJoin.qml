// The first start against the public relay, over TLS with the pinned certificate: nothing to type.
// relayAddress says what to expect: "trusted" (the right certificate) or "refused" (another one).
import QtQuick 1.1

QtObject {
    id: drive
    property variant client: app.testClient
    property int waited: 0
    property bool ready: false

    function page() { return app.pageStack.currentPage; }
    function onPage(name) { return page() !== null && page().objectName === name; }
    // A picture from the relay that really arrived: it is loaded on the engine's own image thread.
    // A list's header and rows are children of its contentItem.
    function picture(item) {
        if (item.source !== undefined && String(item.source).indexOf("/api/v1/icons/") >= 0 && item.status === Image.Ready)
            return true;
        var inside = item.contentItem ? [item.contentItem] : [];
        for (var i = 0; i < item.children.length; i++)
            inside.push(item.children[i]);
        for (i = 0; i < inside.length; i++)
            if (picture(inside[i]))
                return true;
        return false;
    }
    function finish() {
        harness.shot(relayAddress);
        timer.stop();
        harness.done();
    }

    function tick() {
        waited += 200;
        if (waited > 60000) {
            harness.fail("timed out (page " + (page() ? page().objectName : page()) + ", " + client.base + ", rows " + client.viewModel.count + ")");
            finish();
        } else if (relayAddress === "refused") {
            if (onPage("setup") && page().error !== "") {
                if (client.configured)
                    harness.fail("signed up with a relay whose certificate is not ours");
                harness.log("refused: " + page().error);
                finish();
            }
        } else if (!ready) {
            if (onPage("home") && client.viewModel.count > 0 && !client.loading) {
                if (!client.open || client.base.indexOf("https://") !== 0)
                    harness.fail("not on the public relay: " + client.base);
                ready = true;
                app.openTab("feeds");
            }
        } else if (picture(page())) {
            harness.log("signed up over TLS; list and a picture from the relay loaded");
            finish();
        }
    }

    property Timer timer: Timer { interval: 200; repeat: true; running: true; onTriggered: drive.tick() }
}
