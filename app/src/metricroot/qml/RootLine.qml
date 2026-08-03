import QtQuick
import QtQuick.Shapes
// The root: a line from the selected contribution, down through the gutter, to its rows.
Shape {
    id: s
    property color color: Theme.ink
    property point from: Qt.point(0, 0)     // selected mark
    property point to: Qt.point(0, 0)       // marker in the evidence heading
    property real floorY: 0                 // top edge of the evidence area
    property bool shown: false
    property real grow: 0
    readonly property bool straight: Math.abs(from.x - to.x) < 4
    readonly property real r: 10
    preferredRendererType: Shape.CurveRenderer
    visible: grow > 0 && shown
    function play() { if (Theme.reduceMotion) { an.stop(); grow = 1 } else an.restart() }
    NumberAnimation { id: an; target: s; property: "grow"; from: 0; to: 1; duration: 340; easing.type: Easing.OutCubic }
    ShapePath {
        strokeColor: s.color; strokeWidth: 2; fillColor: "transparent"; capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
        trim.start: 0; trim.end: s.grow
        PathSvg { path: s.straight
            ? "M" + s.from.x + " " + s.from.y + "V" + s.to.y
            : "M" + s.from.x + " " + s.from.y + "V" + (s.floorY - s.r) + "a" + s.r + " " + s.r + " 0 0 1 " + (-s.r) + " " + s.r + "H" + (s.to.x + s.r) + "a" + s.r + " " + s.r + " 0 0 0 " + (-s.r) + " " + s.r + "V" + s.to.y }
    }
}
