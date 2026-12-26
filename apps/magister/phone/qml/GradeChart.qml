import QtQuick 1.1

// A subject's grades as a line, oldest first, with the pass mark. Lines are turned rectangles: Qt Quick 1.1 has no canvas.
Item {
    id: chart
    property variant points: []         // [{v, ok}], see Api.chartPoints
    property real low: reach(-1)
    property real high: reach(1)
    height: 84

    // Down to the lowest grade or up to the highest one, with the pass mark always in sight.
    function reach(way) {
        var end = 5.5 + way * 0.5;
        for (var i = 0; i < points.length; i++) end = way * Math.max(way * end, way * points[i].v);
        return end;
    }
    function px(i) { return points.length < 2 ? width / 2 : 7 + i * (width - 50) / (points.length - 1); }
    function py(v) { return 9 + (high - v) / (high - low) * (height - 18); }

    Rectangle { width: parent.width - 30; height: 1; y: chart.py(5.5); color: ui.faint; opacity: 0.6 }
    Txt { anchors.right: parent.right; y: chart.py(5.5) - 9; text: "5,5"; color: ui.faint; font.pixelSize: ui.tiny }
    Repeater {
        model: Math.max(0, chart.points.length - 1)
        delegate: Rectangle {
            property real dx: chart.px(index + 1) - chart.px(index)
            property real dy: chart.py(chart.points[index + 1].v) - chart.py(chart.points[index].v)
            x: chart.px(index)
            y: chart.py(chart.points[index].v) - 1
            width: Math.sqrt(dx * dx + dy * dy)
            height: 3
            color: ui.accent
            smooth: true
            transformOrigin: Item.Left
            rotation: Math.atan2(dy, dx) * 180 / Math.PI
        }
    }
    Repeater {
        model: chart.points
        delegate: Rectangle {
            property bool newest: index === chart.points.length - 1
            width: newest ? 14 : 9
            height: width
            radius: width / 2
            x: chart.px(index) - width / 2
            y: chart.py(modelData.v) - width / 2
            color: modelData.ok ? ui.accent : ui.bad
            border { width: newest ? 3 : 0; color: ui.card }
        }
    }
}
