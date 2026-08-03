import QtQuick
import QtQuick.Controls.Basic
// Segmented choice. model: [{value,label}]
FocusScope {
    id: s
    property var model: []
    property var value
    property string name
    signal picked(var value)
    readonly property int current: { for (var i = 0; i < model.length; i++) if (model[i].value === value) return i; return -1 }
    implicitWidth: row.implicitWidth + 4; implicitHeight: 28
    Accessible.role: Accessible.PageTabList; Accessible.name: name
    Rectangle { anchors.fill: parent; radius: Theme.rControl; color: Theme.sunken }
    Rectangle {
        readonly property Item cur: s.current >= 0 && rep.count > s.current ? rep.itemAt(s.current) : null
        visible: !!cur; x: cur ? cur.x + 2 : 0; y: 2; width: cur ? cur.width : 0; height: parent.height - 4
        radius: Theme.rControl - 2; color: Theme.raised; border.width: 1; border.color: Theme.line
        Behavior on x { enabled: s.visible; NumberAnimation { duration: Theme.dur(180); easing.type: Easing.OutCubic } }
        Behavior on width { enabled: s.visible; NumberAnimation { duration: Theme.dur(180); easing.type: Easing.OutCubic } }
    }
    Row {
        id: row; x: 2; y: 2
        Repeater {
            id: rep; model: s.model
            AbstractButton {
                id: ab
                required property var modelData
                required property int index
                height: s.height - 4; width: Math.min(lab.implicitWidth + 22, 170)
                focus: index === Math.max(0, s.current)
                focusPolicy: index === Math.max(0, s.current) ? Qt.StrongFocus : Qt.ClickFocus
                Accessible.role: Accessible.PageTab; Accessible.name: modelData.label; Accessible.selected: index === s.current
                onClicked: s.picked(modelData.value)
                Keys.onRightPressed: if (index < rep.count - 1) { s.picked(s.model[index + 1].value); rep.itemAt(index + 1).forceActiveFocus(Qt.TabFocusReason) }
                Keys.onLeftPressed: if (index > 0) { s.picked(s.model[index - 1].value); rep.itemAt(index - 1).forceActiveFocus(Qt.TabFocusReason) }
                contentItem: T { id: lab; text: ab.modelData.label; size: Theme.small; horizontalAlignment: Text.AlignHCenter
                    font.weight: Font.Medium; color: ab.index === s.current || ab.hovered ? Theme.ink : Theme.ink2 }
                background: Item { FocusRing { target: ab; anchors.margins: -2; radius: Theme.rControl } }
            }
        }
    }
}
