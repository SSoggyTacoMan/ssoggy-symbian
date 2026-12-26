import QtQuick 2.15
Item {
    id: stack
    property var pages: []
    property Item currentPage: null
    property int depth: 0
    property bool busy: false
    clip: true

    function _create(page, props) {
        var obj = page;
        if (typeof page === "string" || page instanceof Object && page.toString().indexOf("http") === 0 || ("" + page).indexOf(".qml") > 0) {
            var c = Qt.createComponent(page);
            if (c.status !== Component.Ready) { console.error("PageStack: " + c.errorString()); return null; }
            obj = c.createObject(stack, props || {});
        } else if (page && page.createObject) {
            obj = page.createObject(stack, props || {});
        } else if (props) {
            for (var k in props) obj[k] = props[k];
        }
        obj.parent = stack;
        obj.anchors.fill = stack;
        obj.pageStack = stack;
        return obj;
    }
    function _activate(p) { p.visible = true; p.status = 1; p.status = 2; currentPage = p; depth = pages.length; }
    function _deactivate(p) { if (!p) return; p.status = 3; p.status = 0; p.visible = false; }

    function push(page, props) {
        var p = _create(page, props);
        if (!p) return null;
        _deactivate(currentPage);
        pages.push(p);
        _activate(p);
        return p;
    }
    function pop() {
        if (pages.length <= 1) return null;
        var old = pages.pop();
        _deactivate(old);
        old.destroy(100);
        _activate(pages[pages.length - 1]);
        return old;
    }
    function replace(page, props) { var old = pages.pop(); _deactivate(old); if (old) old.destroy(100); return push(page, props); }
    function clear() { while (pages.length) { var p = pages.pop(); _deactivate(p); p.destroy(100); } currentPage = null; depth = 0; }
}
