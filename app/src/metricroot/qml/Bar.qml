import QtQuick
import QtQuick.Controls.Basic
ScrollBar {
    id: b
    implicitWidth: orientation === Qt.Vertical ? 10 : 40; implicitHeight: orientation === Qt.Vertical ? 40 : 10
    padding: 2; minimumSize: 0.06
    contentItem: Rectangle { radius: 3; color: Theme.lineStrong; opacity: b.pressed ? .9 : b.hovered ? .7 : .45 }
    background: null
    visible: size < 0.999
}
