import QtQuick
import QtQuick.Controls.Basic
MenuItem {
    id: i
    property string note
    implicitHeight: note ? 46 : 30; implicitWidth: 220
    opacity: enabled ? 1 : .45
    indicator: null; arrow: null
    contentItem: Column { leftPadding: 5; anchors.verticalCenter: parent.verticalCenter
        topPadding: i.note ? 0 : 2
        T { text: i.text }
        T { visible: !!i.note; text: i.note; size: Theme.micro; color: Theme.ink3; width: i.width - 24 } }
    background: Rectangle { radius: 6; color: i.highlighted ? Theme.selected : "transparent" }
}
