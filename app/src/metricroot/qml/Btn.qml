import QtQuick
import QtQuick.Controls.Basic
Button {
    id: b
    property string kind: "secondary"   // primary | secondary | quiet
    property string iconName
    property string tip
    property bool menuArrow: false
    readonly property color fg: kind === "primary" ? Theme.actionInk : Theme.ink
    implicitHeight: Theme.control
    implicitWidth: Math.max(implicitHeight, row.implicitWidth + (text ? 24 : 14))
    padding: 0; focusPolicy: Qt.StrongFocus
    Accessible.name: text || tip
    opacity: enabled ? 1 : 0.45
    scale: down && !Theme.reduceMotion ? 0.975 : 1
    Behavior on scale { NumberAnimation { duration: Theme.dur(110); easing.type: Easing.OutCubic } }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent; spacing: 7
            Icon { visible: !!b.iconName; name: b.iconName; color: b.kind === "primary" ? b.fg : Theme.ink2; anchors.verticalCenter: parent.verticalCenter }
            T { visible: !!b.text; text: b.text; color: b.fg; font.weight: Font.Medium; anchors.verticalCenter: parent.verticalCenter }
            Icon { visible: b.menuArrow; name: "chevron"; size: 12; color: b.fg; opacity: .7; anchors.verticalCenter: parent.verticalCenter }
        }
    }
    background: Rectangle {
        radius: Theme.rControl
        color: b.kind === "primary" ? Theme.action : b.kind === "secondary" ? Theme.raised : "transparent"
        border.width: b.kind === "secondary" ? 1 : 0
        border.color: Theme.dark ? Theme.lineStrong : "#b9c8d0"
        Rectangle { anchors.fill: parent; radius: parent.radius
            color: b.kind === "primary" ? (Theme.dark ? "#000000" : "#ffffff") : Theme.ink
            opacity: b.down ? 0.12 : b.hovered && b.enabled ? 0.06 : 0 }
        FocusRing { target: b }
    }
    Tip { text: b.tip; visible: !!b.tip && b.hovered }
}
