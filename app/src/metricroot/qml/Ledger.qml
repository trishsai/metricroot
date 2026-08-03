import QtQuick
import QtQuick.Controls.Basic
// A waterfall that is also a sum: earlier total, one line per kind of change, later total.
FocusScope {
    id: l
    property var bridge: []
    property var summary: ({})
    property string selectedId: ""
    property string hoverId: ""
    signal picked(string id)
    signal cleared()
    readonly property int rowH: 27
    readonly property real wLabel: 132
    readonly property real wCount: 56
    readonly property real wDelta: 118
    readonly property real plotX: 22 + wLabel + wCount + 16
    readonly property real plotW: Math.max(40, width - plotX - wDelta)
    readonly property var dom: {
        var lo = Math.min(summary.earlier || 0, summary.later || 0), hi = Math.max(summary.earlier || 0, summary.later || 0)
        for (var i = 0; i < bridge.length; i++) { lo = Math.min(lo, bridge[i].start, bridge[i].end); hi = Math.max(hi, bridge[i].start, bridge[i].end) }
        var p = (hi - lo) * 0.05 || 1
        return [lo - p, hi + p]
    }
    function px(v) { return (v - dom[0]) / (dom[1] - dom[0]) * plotW }
    implicitHeight: (bridge.length + 2) * rowH + 2
    function rowY(id) { for (var i = 0; i < bridge.length; i++) if (bridge[i].id === id) return (i + 1) * rowH + rowH / 2; return -1 }

    component TotalRow: Item {
        id: tr
        property string label
        property string value
        property real v
        width: l.width; height: l.rowH
        T { x: 22; width: l.wLabel; height: parent.height; text: tr.label; strong: true }
        Rectangle { x: l.plotX + l.px(tr.v) - 1; y: 6; width: 2; height: parent.height - 12; radius: 1; color: Theme.ink }
        T { anchors.right: parent.right; anchors.rightMargin: 8; height: parent.height; text: tr.value; strong: true; horizontalAlignment: Text.AlignRight }
    }

    TotalRow { label: "Earlier total"; value: l.summary.earlierText || ""; v: l.summary.earlier || 0 }
    Repeater {
        id: rep; model: l.bridge
        AbstractButton {
            id: r
            required property var modelData
            required property int index
            readonly property bool sel: l.selectedId === modelData.id
            readonly property bool dim: l.selectedId !== "" && !sel
            y: (index + 1) * l.rowH; width: l.width; height: l.rowH
            enabled: modelData.count > 0
            focus: index === 0; focusPolicy: Qt.StrongFocus
            Accessible.name: modelData.label + ", " + modelData.countText + ", " + modelData.deltaText + (sel ? ", selected" : "")
            onClicked: sel ? l.cleared() : l.picked(modelData.id)
            Keys.onDownPressed: { var n = rep.itemAt(index + 1); if (n) n.forceActiveFocus(Qt.TabFocusReason) }
            Keys.onUpPressed: { var n = rep.itemAt(index - 1); if (n) n.forceActiveFocus(Qt.TabFocusReason) }
            Keys.onReturnPressed: clicked()
            background: Rectangle { x: 0; width: parent.width; height: parent.height; radius: 6
                color: r.sel ? Theme.selected : r.hovered && r.enabled ? Theme.hover : "transparent"
                FocusRing { target: r; anchors.margins: -1; radius: 7 } }
            contentItem: Item {
                Rectangle { x: 6; width: 9; height: 9; radius: 2; anchors.verticalCenter: parent.verticalCenter; color: Theme.classColor(r.modelData.id); opacity: r.enabled ? 1 : .35 }
                T { x: 22; width: l.wLabel; height: parent.height; text: r.modelData.label; color: r.enabled ? Theme.ink : Theme.ink3 }
                T { x: 22 + l.wLabel; width: l.wCount; height: parent.height; horizontalAlignment: Text.AlignRight; text: r.modelData.count.toLocaleString(Qt.locale("en_US"), "f", 0); color: Theme.ink3 }
                // Step from the running total above
                Rectangle { x: l.plotX + l.px(r.modelData.start) - .5; y: -l.rowH / 2 + 7; width: 1; height: l.rowH - 14; color: Theme.lineStrong; opacity: .55 }
                Rectangle {
                    readonly property real a: l.px(r.modelData.start)
                    readonly property real b: l.px(r.modelData.end)
                    x: l.plotX + Math.min(a, b); width: r.modelData.count > 0 ? Math.max(2, Math.abs(b - a)) : 0; height: 13; radius: 3
                    anchors.verticalCenter: parent.verticalCenter
                    color: Theme.classColor(r.modelData.id); opacity: r.dim ? .35 : 1
                    Behavior on opacity { NumberAnimation { duration: Theme.dur(140) } }
                }
                T { anchors.right: parent.right; anchors.rightMargin: 8; height: parent.height; text: r.modelData.deltaText; horizontalAlignment: Text.AlignRight; font.weight: Font.Medium; color: r.enabled ? Theme.ink : Theme.ink3 }
            }
        }
    }
    Rectangle { y: (l.bridge.length + 1) * l.rowH; x: 22; width: l.width - 22; height: 1; color: Theme.lineStrong; opacity: .6 }
    TotalRow { y: (l.bridge.length + 1) * l.rowH + 1; label: "Later total"; value: l.summary.laterText || ""; v: l.summary.later || 0 }
}
