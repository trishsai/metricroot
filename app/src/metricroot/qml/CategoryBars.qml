import QtQuick
import QtQuick.Controls.Basic
// Net change per category, split by kind of change around a zero line.
FocusScope {
    id: c
    property var rows: []
    property var selection: ({ kind: "all" })
    signal picked(string key, string component)
    signal cleared()
    readonly property int rowH: 27
    readonly property real wLabel: Math.min(170, Math.max(110, width * .27))
    readonly property real wDelta: 110
    readonly property real plotX: 22 + wLabel + 8
    readonly property real plotW: Math.max(40, width - plotX - wDelta)
    readonly property var dom: {
        var lo = 0, hi = 0
        for (var i = 0; i < rows.length; i++) { var n = 0, p = 0, s = rows[i].segments || []
            for (var j = 0; j < s.length; j++) s[j].delta < 0 ? n += s[j].delta : p += s[j].delta
            lo = Math.min(lo, n); hi = Math.max(hi, p) }
        return lo === hi ? [-1, 1] : [lo, hi]
    }
    readonly property real zero: -dom[0] / (dom[1] - dom[0]) * plotW
    readonly property real k: plotW / (dom[1] - dom[0])
    function laid(segs) {
        var out = [], n = 0, p = 0
        for (var j = 0; j < segs.length; j++) { var s = segs[j]; if (s.delta === 0) continue
            var w = Math.abs(s.delta) * k
            if (s.delta < 0) { out.push({ seg: s, x: zero - n - w, w: w }); n += w } else { out.push({ seg: s, x: zero + p, w: w }); p += w } }
        return out
    }
    function rowY(key) { for (var i = 0; i < rows.length; i++) if (rows[i].key === key) return Math.max(rowH / 2, Math.min(height - 8, i * rowH + rowH / 2 - lv.contentY)); return -1 }
    readonly property real scrollY: lv.contentY
    implicitHeight: rows.length * rowH

    Rectangle { x: c.plotX + c.zero - .5; width: 1; height: Math.min(parent.height, lv.contentHeight); color: Theme.lineStrong; opacity: .55 }
    ListView {
        id: lv
        anchors.fill: parent; model: c.rows; clip: true; boundsBehavior: Flickable.StopAtBounds; focus: true; keyNavigationEnabled: true
        interactive: contentHeight > height
        ScrollBar.vertical: Bar {}
        delegate: AbstractButton {
            id: r
            required property var modelData
            required property int index
            readonly property bool sel: c.selection.kind === "category" && c.selection.id === modelData.key
            readonly property bool whole: sel && !c.selection.component
            readonly property bool dim: c.selection.kind === "category" && !sel
            readonly property bool tail: modelData.isTail === true
            width: lv.width; height: c.rowH
            focusPolicy: Qt.StrongFocus
            Accessible.name: modelData.label + ", change " + modelData.deltaText + (sel ? ", selected" : "")
            onClicked: whole ? c.cleared() : c.picked(modelData.key, "")
            Keys.onReturnPressed: clicked()
            Keys.onDownPressed: { if (index < lv.count - 1) { lv.currentIndex = index + 1; lv.currentItem.forceActiveFocus(Qt.TabFocusReason) } }
            Keys.onUpPressed: { if (index > 0) { lv.currentIndex = index - 1; lv.currentItem.forceActiveFocus(Qt.TabFocusReason) } }
            // Left and right walk through the segments of this category
            Keys.onRightPressed: step(1)
            Keys.onLeftPressed: step(-1)
            function step(d) {
                var s = modelData.segments.filter(x => x.delta !== 0); if (!s.length) return
                var i = sel ? s.findIndex(x => x.id === c.selection.component) : -1
                i = i < 0 ? (d > 0 ? 0 : s.length - 1) : i + d
                c.picked(modelData.key, i < 0 || i >= s.length ? "" : s[i].id)
            }
            background: Rectangle { radius: 6; color: r.sel ? Theme.selected : r.hovered && r.enabled ? Theme.hover : "transparent"; FocusRing { target: r; anchors.margins: -1; radius: 7 } }
            contentItem: Item {
                T { x: 22; width: c.wLabel; height: parent.height; text: r.modelData.label; font.italic: r.modelData.isBlank === true; color: r.tail ? Theme.ink3 : Theme.ink }
                Repeater { model: c.laid(r.modelData.segments || [])
                    Rectangle {
                        id: seg
                        required property var modelData
                        readonly property bool on: r.whole || (r.sel && c.selection.component === modelData.seg.id)
                        x: c.plotX + modelData.x + (modelData.w > 4 ? .75 : 0); width: Math.max(1.5, modelData.w - (modelData.w > 4 ? 1.5 : 0)); height: 13; radius: 3; y: 7
                        color: Theme.classColor(modelData.seg.id)
                        opacity: r.dim || (r.sel && !on) ? .35 : hv.hovered ? .85 : 1
                        Behavior on opacity { NumberAnimation { duration: Theme.dur(140) } }
                        HoverHandler { id: hv; margin: 4; cursorShape: Qt.PointingHandCursor }
                        TapHandler { gesturePolicy: TapHandler.ReleaseWithinBounds; margin: 4; onTapped: c.picked(r.modelData.key, seg.on && !r.whole ? "" : seg.modelData.seg.id) }
                        Tip { delay: 150; visible: hv.hovered; text: seg.modelData.seg.label + ": " + seg.modelData.seg.deltaText + " from " + seg.modelData.seg.count + (seg.modelData.seg.count === 1 ? " record" : " records") }
                    } }
                T { anchors.right: parent.right; anchors.rightMargin: lv.interactive ? 14 : 8; height: parent.height; text: r.modelData.deltaText; font.weight: Font.Medium; horizontalAlignment: Text.AlignRight }
            }
        }
    }
}
