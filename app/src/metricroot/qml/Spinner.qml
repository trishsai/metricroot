import QtQuick
import QtQuick.Shapes
Item {
    id: s
    property color color: Theme.ink2
    implicitWidth: 16; implicitHeight: 16
    Shape { anchors.fill: parent; preferredRendererType: Shape.CurveRenderer
        ShapePath { strokeColor: s.color; strokeWidth: 2; fillColor: "transparent"; capStyle: ShapePath.RoundCap
            PathAngleArc { centerX: 8; centerY: 8; radiusX: 6; radiusY: 6; startAngle: 0; sweepAngle: 250 } }
        RotationAnimation on rotation { running: s.visible && !Theme.reduceMotion; from: 0; to: 360; duration: 900; loops: Animation.Infinite }
    }
}
