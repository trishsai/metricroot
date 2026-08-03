import QtQuick
import QtQuick.Shapes
// One set, drawn on a 16 grid at one weight.
Item {
    id: root
    property string name
    property color color: Theme.ink2
    property real size: 16
    property real weight: 1.5
    implicitWidth: size; implicitHeight: size
    readonly property var paths: ({
        plus: "M8 3v10M3 8h10",
        close: "M4 4l8 8M12 4l-8 8",
        check: "M3.2 8.6l3.2 3.2 6.4-7.2",
        arrow: "M2.5 8h11M9.5 4l4 4-4 4",
        chevron: "M4 6l4 4 4-4",
        right: "M6 4l4 4-4 4",
        search: "M7 11.5a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zM10.4 10.4L13.5 13.5",
        file: "M4 2h5l3.5 3.5V14H4zM9 2v3.5h3.5",
        swap: "M3 5.5h9.5M10 3l2.5 2.5L10 8M13 10.5H3.5M6 8l-2.5 2.5L6 13",
        warn: "M8 2.4L14.2 13.2H1.8zM8 6.4v3.2M8 11.3v.4",
        stop: "M5.4 2h5.2L14 5.4v5.2L10.6 14H5.4L2 10.6V5.4zM8 5v3.6M8 10.7v.4",
        info: "M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12zM8 7.4V11M8 5v.3",
        ok: "M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12zM5.4 8.2l1.9 1.9 3.4-3.9",
        save: "M8 2.5v7.5M5 7l3 3 3-3M2.8 12.8h10.4",
        again: "M13 8a5 5 0 1 1-1.6-3.7M13 2.5v3h-3",
        more: "M3.5 8h.1M8 8h.1M12.4 8h.1",
        gear: "M2.5 5h6M12 5h1.5M2.5 11H4M7.5 11h6M10.2 6.8a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6zM5.8 12.8a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6z",
        side: "M2.5 3h11v10h-11zM6.3 3v10",
        up: "M8 12.5v-9M4.5 7L8 3.5 11.5 7",
        down: "M8 3.5v9M4.5 9L8 12.5 11.5 9",
        copy: "M5.5 5.5h7v8h-7zM3.5 10.5v-8h7"
    })
    Shape {
        width: 16; height: 16
        scale: root.size / 16; transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: root.color; strokeWidth: root.name === "more" ? 2 : root.weight
            fillColor: "transparent"; capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.paths[root.name] || "" }
        }
    }
}
