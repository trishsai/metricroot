import QtQuick
import QtQuick.Controls.Basic
// Checkbox or radio mark centred in a large hit area.
AbstractButton {
    id: t
    property bool on: false
    property bool round: false
    property string tip
    implicitWidth: 76; implicitHeight: 34
    focusPolicy: Qt.StrongFocus
    Accessible.role: round ? Accessible.RadioButton : Accessible.CheckBox
    Accessible.checkable: true; Accessible.checked: on
    contentItem: Item {
        Rectangle {
            anchors.centerIn: parent; width: 18; height: 18; radius: t.round ? 9 : 5
            color: t.on ? Theme.action : t.hovered && t.enabled ? Theme.hover : "transparent"
            border.width: t.on ? 0 : 1.5; border.color: Theme.lineStrong; opacity: t.enabled ? 1 : .28
            Icon { anchors.centerIn: parent; visible: t.on && !t.round; name: "check"; size: 12; weight: 2.2; color: Theme.actionInk }
            Rectangle { anchors.centerIn: parent; visible: t.on && t.round; width: 7; height: 7; radius: 4; color: Theme.actionInk }
            FocusRing { target: t; radius: t.round ? 12 : 8 }
        }
    }
    background: null
    Tip { text: t.tip; visible: !!t.tip && t.hovered }
}
