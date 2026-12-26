import QtQuick 1.1
import "stack.js" as Stack
Item {
    id: stack
    property Item currentPage: null
    property int depth: 0
    property bool busy: false
    clip: true

    function _create(page, props) {
        var obj = page;
        if (typeof page === "string" || page instanceof Object && page.toString().indexOf("http") === 0 || ("" + page).indexOf(".qml") > 0) {
            var c = Qt.createComponent(page);
            if (c.status !== Component.Ready) { console.log("PageStack: " + c.errorString()); return null; }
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
    function _activate(p) { p.visible = true; p.status = 1; p.status = 2; currentPage = p; depth = Stack.pages.length; }
    function _deactivate(p) { if (!p) return; p.status = 3; p.status = 0; p.visible = false; }

    function push(page, props) {
        var p = _create(page, props);
        if (!p) return null;
        _deactivate(currentPage);
        Stack.pages.push(p);
        _activate(p);
        return p;
    }
    function _drop() {
        var old = Stack.pages.pop();
        _deactivate(old);
        old.destroy(100);
    }
    function pop() {
        if (Stack.pages.length <= 1) return null;
        _drop();
        _activate(Stack.pages[Stack.pages.length - 1]);
        return currentPage;
    }
    function replace(page, props) { if (Stack.pages.length) _drop(); return push(page, props); }
    function clear() { while (Stack.pages.length) _drop(); currentPage = null; depth = 0; }
}
