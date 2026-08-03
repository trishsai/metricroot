import QtQuick
import QtQuick.Shapes
// The Metricroot mark: an m whose stems step down to the records.
Item {
    id: m
    property real size: 22
    implicitWidth: size; implicitHeight: size
    Shape { width: 64; height: 64; scale: m.size / 64; transformOrigin: Item.TopLeft; preferredRendererType: Shape.CurveRenderer
        ShapePath { strokeColor: Theme.ink; strokeWidth: 8; fillColor: "transparent"; capStyle: ShapePath.FlatCap; PathSvg { path: "M10 32V19a9 9 0 0 1 9-9h26a9 9 0 0 1 9 9v9M32 10v34" } }
        ShapePath { strokeColor: Theme.dark ? "#4fc3ad" : "#1c917d"; strokeWidth: 8; fillColor: "transparent"; capStyle: ShapePath.FlatCap; PathSvg { path: "M54 33v23" } } }
}
