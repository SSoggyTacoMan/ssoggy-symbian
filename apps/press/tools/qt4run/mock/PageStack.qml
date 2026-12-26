// The harness PageStack for QtQuick 1.1: a QML 1 property can't hold a list of pages, so they live in pages.js.
import QtQuick 1.1
import "pages.js" as P

Item {
    id: stack
    property Item currentPage: null
    property int depth: 0
    property bool busy: false
    clip: true

    function push(page, props) {
        var c = Qt.createComponent(page);
        if (c.status !== Component.Ready) {
            console.log(c.errorString());
            return null;
        }
        var obj = c.createObject(stack, props || {});
        obj.anchors.fill = stack;
        obj.pageStack = stack;
        deactivate(currentPage);
        P.pages.push(obj);
        activate(obj);
        return obj;
    }
    function activate(p) { p.visible = true; p.status = 1; p.status = 2; currentPage = p; depth = P.pages.length; }
    function deactivate(p) { if (!p) return; p.status = 3; p.status = 0; p.visible = false; }
    function pop() {
        if (P.pages.length <= 1)
            return null;
        var old = P.pages.pop();
        deactivate(old);
        old.destroy(100);
        activate(P.pages[P.pages.length - 1]);
        return old;
    }
    function clear() {
        while (P.pages.length) {
            var p = P.pages.pop();
            deactivate(p);
            p.destroy(100);
        }
        currentPage = null;
        depth = 0;
    }
}
