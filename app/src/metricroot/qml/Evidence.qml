import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
// The rows behind whatever is selected above.
FocusScope {
    id: e
    readonly property var res: app.result
    readonly property var ev: app.result.evidence
    readonly property var sel: res.selection
    property int row: -1
    property bool held: false       // the result is unreliable and nobody asked to see it anyway
    readonly property bool hide: held && sel.kind === "all"
    property var rec: null
    readonly property color tone: sel.kind === "class" ? Theme.classColor(sel.id) : sel.kind === "category" && sel.component ? Theme.classColor(sel.component) : sel.kind === "check" ? Theme.cUncertain : Theme.ink2
    readonly property real markerX: 27
    signal exportRows()
    function focusSearch() { search.forceActiveFocus(Qt.ShortcutFocusReason); search.selectAll() }
    function openRow(r) { row = r; rec = r >= 0 && r < ev.rowCountTotal ? ev.record(r) : null; if (r >= 0) tv.positionViewAtRow(r, TableView.Contain) }
    onSelChanged: { openRow(-1); tv.contentY = 0; settle.restart() }

    // Rows settle in place after a new selection. Nothing moves.
    NumberAnimation { id: settle; target: tv; property: "opacity"; from: Theme.reduceMotion ? 1 : .25; to: 1; duration: Theme.dur(220); easing.type: Easing.OutCubic }

    RowLayout {
        id: hd
        x: 22; y: 14; width: parent.width - 54; height: 30; spacing: 0
        Rectangle { width: 10; height: 10; radius: 2; color: e.tone; Layout.rightMargin: 12; Behavior on color { ColorAnimation { duration: Theme.dur(160) } } }
        T { text: e.hide ? "Evidence" : e.sel.title || ""; strong: true; size: Theme.head; Layout.maximumWidth: 420 }
        T { visible: !e.hide; text: e.sel.countText || ""; color: Theme.ink2; Layout.leftMargin: 14 }
        T { visible: !e.hide; text: e.sel.deltaText || ""; font.weight: Font.Medium; Layout.leftMargin: 14 }
        Btn { visible: e.sel.kind !== "all"; kind: "quiet"; text: "Show all changes"; implicitHeight: 26; Layout.leftMargin: 8; onClicked: e.res.clearSelection() }
        Item { Layout.fillWidth: true }
        Spinner { visible: e.ev.loading; Layout.rightMargin: 10 }
        T { visible: search.text.length > 0; text: e.ev.sumText + " in view"; color: Theme.ink2; Layout.rightMargin: 12 }
        Field { id: search; iconName: "search"; placeholderText: "Find a key or category"; Layout.preferredWidth: 200; onTextChanged: deb.restart(); Keys.onEscapePressed: { text = ""; tv.forceActiveFocus() }
            Timer { id: deb; interval: 180; onTriggered: { e.openRow(-1); e.ev.setSearch(search.text) } } }
        Btn { Layout.leftMargin: 8; iconName: "save"; text: "Save rows"; tip: "Save these rows as CSV"; implicitHeight: 28; onClicked: e.exportRows() }
    }

    readonly property var heads: ev.headers || []
    // A figure is never cut short: leave room for one as long as the totals
    readonly property real figureW: { var s = res.summary || {}; return Math.max((s.earlierText || "").length, (s.laterText || "").length, (s.deltaText || "").length) * 7.4 + 30 }
    readonly property var widths: {
        var h = heads, avail = tableBox.width - 32
        var base = h.map((x, i) => i === 1 ? 124
            : x.numeric ? Math.max(i >= 2 && i <= 4 ? figureW : 0, Math.min(200, x.title.length * 6 + 34))
            : Math.max(x.widthHint || 110, Math.min(200, x.title.length * 7 + 26)))
        var sum = base.reduce((a, b) => a + b, 0)
        if (!h.length || avail <= 0) return base
        // Category names tighten a little before anyone has to scroll sideways.
        // Figures, status and keys keep their width: a cut key identifies nothing.
        if (sum >= avail) {
            var floor = base.map((b, i) => i === 1 || h[i].numeric ? b : i === 0 ? Math.min(b, 200) : Math.min(b, Math.max(90, b * .62)))
            var least = floor.reduce((a, b) => a + b, 0), k = (avail - least) / (sum - least)
            return least <= avail ? base.map((b, i) => floor[i] + (b - floor[i]) * k) : base
        }
        var extra = (avail - sum) / h.length
        return base.map(b => b + extra)
    }
    onWidthsChanged: tv.forceLayout()

    Item {
        id: tableBox
        visible: !e.hide
        anchors { left: parent.left; right: insp.left; top: hd.bottom; bottom: parent.bottom; topMargin: 8 }
        Item {
            id: heading
            width: parent.width; height: 28; clip: true
            Row { x: 16 - tv.contentX
                Repeater { model: e.heads
                    AbstractButton {
                        id: h
                        required property var modelData
                        required property int index
                        readonly property bool cur: e.ev.sortColumn === index
                        width: e.widths[index] || 100; height: 28; enabled: modelData.sortable !== false
                        focusPolicy: Qt.TabFocus
                        Accessible.name: "Sort by " + modelData.title + (cur ? (e.ev.sortDescending ? ", descending" : ", ascending") : "")
                        onClicked: { e.openRow(-1); e.ev.sortBy(index) }
                        background: FocusRing { target: h; anchors.margins: 0 }
                        contentItem: Item {
                            Row { spacing: 4; height: parent.height
                                x: h.modelData.numeric ? parent.width - width - 12 : 11
                                T { text: h.modelData.title; size: Theme.small; color: h.cur || h.hovered ? Theme.ink : Theme.ink3; font.weight: h.cur ? Font.Medium : Font.Normal; height: parent.height; width: Math.min(implicitWidth, h.width - 30) }
                                Icon { visible: h.cur; name: e.ev.sortDescending ? "down" : "up"; size: 11; color: Theme.ink2; anchors.verticalCenter: parent.verticalCenter } }
                        }
                    } } }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
        }
        TableView {
            id: tv
            anchors { top: heading.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 16 }
            clip: true; boundsBehavior: Flickable.StopAtBounds; reuseItems: true; focus: true; activeFocusOnTab: true
            model: e.ev; alternatingRows: false; pointerNavigationEnabled: false; keyNavigationEnabled: false
            columnWidthProvider: i => e.widths[i] || 100
            rowHeightProvider: () => 30
            ScrollBar.vertical: Bar {} 
            ScrollBar.horizontal: Bar {}
            Accessible.role: Accessible.Table; Accessible.name: "Evidence rows, " + (e.sel.title || "")
            Keys.onDownPressed: e.openRow(Math.min(e.ev.rowCountTotal - 1, e.row + 1))
            Keys.onUpPressed: e.openRow(Math.max(0, e.row - 1))
            Keys.onEscapePressed: e.row >= 0 ? e.openRow(-1) : e.res.clearSelection()
            Keys.onPressed: k => {
                if (k.key === Qt.Key_PageDown) { e.openRow(Math.min(e.ev.rowCountTotal - 1, e.row + 10)); k.accepted = true }
                else if (k.key === Qt.Key_PageUp) { e.openRow(Math.max(0, e.row - 10)); k.accepted = true }
                else if (k.key === Qt.Key_Home) { e.openRow(0); k.accepted = true }
                else if (k.key === Qt.Key_End) { e.openRow(e.ev.rowCountTotal - 1); k.accepted = true }
                else if (k.matches(StandardKey.Copy) && e.row >= 0) { app.copyText(e.ev.rowText(e.row)); k.accepted = true } }
            delegate: Item {
                id: cell
                required property int row
                required property int column
                required property var display
                required property string kind
                required property bool changed
                required property bool numeric
                implicitWidth: 100; implicitHeight: 30
                Rectangle { anchors.fill: parent; color: e.row === cell.row ? Theme.selected : hh.hovered ? Theme.hover : "transparent" }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line; opacity: .6 }
                Rectangle { visible: cell.column === 1; x: 11; width: 8; height: 8; radius: 2; anchors.verticalCenter: parent.verticalCenter; color: Theme.classColor(cell.kind) }
                T { anchors.fill: parent; leftPadding: cell.column === 1 ? 26 : 11; rightPadding: 12
                    text: cell.display === undefined || cell.display === null ? "" : cell.display
                    horizontalAlignment: cell.numeric ? Text.AlignRight : Text.AlignLeft
                    font.weight: cell.column === 0 || cell.column === 2 || (cell.changed && cell.column > 4) ? Font.Medium : Font.Normal
                    color: cell.column < 5 || cell.changed ? Theme.ink : Theme.ink2 }
                HoverHandler { id: hh }
                TapHandler { onTapped: { tv.forceActiveFocus(); e.openRow(e.row === cell.row ? -1 : cell.row) } }
            }
        }
        T { anchors.centerIn: tv; visible: !e.ev.loading && e.ev.rowCountTotal === 0; color: Theme.ink2; text: search.text ? "No rows match “" + search.text + "”." : "No records here." }
    }

    T { visible: e.hide; anchors.centerIn: parent; anchors.verticalCenterOffset: 16; color: Theme.ink2; text: "Use “Show rows” on a check above to see the records it is about." }

    // One record, both versions
    Rectangle {
        id: insp
        readonly property bool open: e.rec !== null
        width: Math.min(380, e.width * .42); height: parent.height; y: 0
        x: open ? e.width - width : e.width
        color: Theme.ground; visible: x < e.width
        Behavior on x { NumberAnimation { duration: Theme.dur(200); easing.type: Easing.OutCubic } }
        Rectangle { width: 1; height: parent.height; color: Theme.line }
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 16; anchors.topMargin: 14; spacing: 4
            RowLayout { Layout.fillWidth: true; spacing: 8
                T { text: e.rec ? e.rec.key : ""; strong: true; size: Theme.head; Layout.fillWidth: true }
                Btn { kind: "quiet"; iconName: "copy"; implicitHeight: 26; tip: "Copy row"; onClicked: app.copyText(e.ev.rowText(e.row)) }
                Btn { kind: "quiet"; iconName: "close"; implicitHeight: 26; tip: "Close record"; onClicked: { e.openRow(-1); tv.forceActiveFocus() } } }
            T { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.ink2; text: e.rec ? e.rec.kindLabel + (e.rec.reason ? ". " + e.rec.reason : "") : "" }
            RowLayout { Layout.fillWidth: true; Layout.topMargin: 10; spacing: 10
                T { text: ""; Layout.preferredWidth: 90 }
                T { text: e.rec && e.rec.earlierRow ? "Earlier, row " + e.rec.earlierRow : "Earlier"; size: Theme.small; color: Theme.ink3; Layout.fillWidth: true; Layout.preferredWidth: 10 }
                T { text: e.rec && e.rec.laterRow ? "Later, row " + e.rec.laterRow : "Later"; size: Theme.small; color: Theme.ink3; Layout.fillWidth: true; Layout.preferredWidth: 10 } }
            ListView {
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; boundsBehavior: Flickable.StopAtBounds
                model: e.rec ? e.rec.fields : []
                ScrollBar.vertical: Bar {}
                delegate: Rectangle {
                    id: fr
                    required property var modelData
                    readonly property real col: (width - 6 - 94 - 10) / 2
                    readonly property var was: modelData.earlier === undefined ? null : modelData.earlier
                    readonly property var now: modelData.later === undefined ? null : modelData.later
                    width: ListView.view.width; height: Math.max(28, Math.max(a.implicitHeight, b.implicitHeight, fn.implicitHeight) + 12); radius: 5
                    color: modelData.changed ? Theme.selected : "transparent"
                    T { id: fn; x: 6; y: 7; width: 84; text: fr.modelData.name; size: Theme.small; color: Theme.ink2; wrapMode: Text.Wrap }
                    T { id: a; x: 100; y: 6; width: fr.col; text: fr.was === null ? (e.rec && e.rec.earlierRow ? "blank" : "") : fr.was; color: fr.was === null ? Theme.ink3 : Theme.ink; wrapMode: Text.Wrap }
                    T { id: b; x: 110 + fr.col; y: 6; width: fr.col; text: fr.now === null ? (e.rec && e.rec.laterRow ? "blank" : "") : fr.now; font.weight: fr.modelData.changed ? Font.DemiBold : Font.Normal; color: fr.now === null ? Theme.ink3 : Theme.ink; wrapMode: Text.Wrap }
                }
            }
        }
    }
}
