import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
// Sources, metric change, contributors, evidence. Top to bottom, one path.
Item {
    id: p
    readonly property var res: app.result
    readonly property var s: res.summary || ({})
    readonly property var sel: res.selection || ({ kind: "all" })
    readonly property bool ready: s.earlierText !== undefined
    readonly property bool unreliable: s.verdict === "unreliable"
    property bool gateOpen: false
    property bool allChecks: false
    property real split: 0.38
    readonly property var loud: (res.checks || []).filter(c => c.severity !== "info")
    readonly property var quiet: (res.checks || []).filter(c => c.severity === "info")
    readonly property var shownChecks: allChecks ? res.checks : loud.slice(0, 2)
    readonly property int figure: Math.max((s.earlierText || "").length, (s.laterText || "").length, (s.deltaText || "").length) * (width > 1080 ? 1 : 1.15) > 11 ? 26 : Theme.hero
    readonly property string runId: s.runId || ""
    onRunIdChanged: { gateOpen = false; allChecks = false; top.contentY = 0 }
    function focusSearch() { ev.focusSearch() }
    function askReport() { reportDlg.open() }
    function askRows(only) { rowsDlg.only = only; rowsDlg.open() }

    FileDialog { id: reportDlg; title: "Save report"; fileMode: FileDialog.SaveFile; nameFilters: ["HTML report (*.html)"]; defaultSuffix: "html"; onAccepted: p.res.exportReport(selectedFile) }
    FolderDialog { id: rowsDlg; property bool only: false; title: "Choose a folder for the CSV files"; onAccepted: p.res.exportRows(selectedFolder, only) }

    // Heading
    RowLayout {
        id: bar
        x: 32; y: 18; width: parent.width - 64; height: 32; spacing: 10
        T { text: p.s.name || ""; strong: true; size: Theme.head; Layout.maximumWidth: 380 }
        T { visible: p.s.isSample === true; text: "Made-up data to look around with"; color: Theme.ink2; Layout.leftMargin: 4 }
        T { visible: !p.s.isSample; text: p.s.whenText || ""; color: Theme.ink3 }
        Item { Layout.fillWidth: true }
        Combo {
            visible: (p.res.runs || []).length > 1; name: "Earlier runs"; subtle: true; implicitWidth: 200; textRole: "label"
            readonly property var opts: (p.res.runs || []).map(r => ({ id: r.runId, label: r.whenText + "  " + r.deltaText }))
            model: opts; currentIndex: (p.res.runs || []).findIndex(r => r.isCurrent)
            onActivated: i => app.openRun(app.currentId, opts[i].id)
        }
        Btn { visible: p.s.isSample === true; kind: "primary"; text: "Compare your files"; onClicked: app.newComparison() }
        Btn { visible: !p.s.isSample; iconName: "again"; text: "Run on new files"; tip: "Keep this setup and choose the next pair"; onClicked: app.rerun(app.currentId) }
        Btn { id: exp; iconName: "save"; text: "Export"; menuArrow: true; onClicked: expMenu.popup(exp, exp.width - expMenu.width, exp.height + 4)
            Pop { id: expMenu
                PopItem { text: "Report"; note: "One HTML file you can read or print"; onTriggered: p.askReport() }
                PopItem { text: "All supporting rows"; note: "CSV files and the manifest"; onTriggered: p.askRows(false) }
                PopItem { text: "Selected rows only"; note: p.sel.title || ""; enabled: p.sel.kind !== "all"; onTriggered: p.askRows(true) } } }
    }

    Flickable {
        id: top
        anchors { left: parent.left; right: parent.right; top: bar.bottom; topMargin: 6 }
        height: Math.max(200, ground.y - y)
        contentHeight: upper.implicitHeight + 36; clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: Bar {}

        ColumnLayout {
            id: upper
            x: 32; y: 12; width: top.width - 64; spacing: 0

            // Sources and metric change
            RowLayout {
                Layout.fillWidth: true; spacing: 0
                Repeater {
                    model: [ { cap: p.s.metricText + ", earlier", big: p.s.earlierText, file: p.s.earlierLabel, rows: p.s.earlierRowsText, now: false },
                             { cap: "Later", big: p.s.laterText, file: p.s.laterLabel, rows: p.s.laterRowsText, now: true } ]
                    RowLayout {
                        id: side
                        required property var modelData
                        required property int index
                        spacing: 0; Layout.alignment: Qt.AlignTop
                        Icon { visible: side.index === 1; name: "arrow"; size: 22; color: Theme.ink3; Layout.leftMargin: 24; Layout.rightMargin: 24; Layout.alignment: Qt.AlignTop; Layout.topMargin: 31 }
                        ColumnLayout { spacing: 2
                            T { text: side.modelData.cap || ""; color: Theme.ink2 }
                            T { text: side.modelData.big || ""; figure: true; size: p.figure; strong: side.modelData.now; color: side.modelData.now ? Theme.ink : Theme.ink2 }
                            T { text: side.modelData.file || ""; size: Theme.small; color: Theme.ink2; elide: Text.ElideMiddle; Layout.maximumWidth: 220; Layout.topMargin: 2 }
                            T { text: side.modelData.rows || ""; size: Theme.small; color: Theme.ink3 }
                        }
                    }
                }
                Rectangle { Layout.leftMargin: p.width > 1080 ? 32 : 22; Layout.rightMargin: p.width > 1080 ? 32 : 22; Layout.preferredWidth: 1; Layout.fillHeight: true; color: Theme.line }
                ColumnLayout { spacing: 2; Layout.alignment: Qt.AlignTop
                    T { text: "Change"; color: Theme.ink2 }
                    T { text: p.s.deltaText || ""; figure: true; size: p.figure; strong: true }
                    T { text: p.s.percentText && p.s.percentText !== "n/a" ? p.s.percentText : "No percentage, the earlier total is zero"; size: Theme.small; color: Theme.ink2; Layout.topMargin: 2 } }
                Item { Layout.fillWidth: true; Layout.minimumWidth: 24 }
                // Can it be trusted
                ColumnLayout {
                    spacing: 5; Layout.alignment: Qt.AlignTop; Layout.preferredWidth: 280; Layout.maximumWidth: 280
                    RowLayout { spacing: 8
                        Icon { size: 18; name: p.s.verdict === "reliable" ? "ok" : p.s.verdict === "caution" ? "warn" : "stop"; color: p.s.verdict === "reliable" ? Theme.cNew : p.s.verdict === "caution" ? Theme.cUncertain : Theme.critMark }
                        T { text: p.s.verdictTitle || ""; strong: true; size: Theme.head; color: p.s.verdict === "reliable" ? Theme.okInk : p.s.verdict === "caution" ? Theme.warnInk : Theme.critInk } }
                    T { Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; color: Theme.ink2; visible: !!text; text: p.s.verdict !== "reliable" && (p.loud.length === 0 || p.unreliable) && p.s.reasons && p.s.reasons.length ? p.s.reasons[0] : "" }
                    T { Layout.fillWidth: true; wrapMode: Text.Wrap; size: Theme.small; color: p.s.reconciles === false ? Theme.critInk : Theme.ink3
                        text: p.s.reconciles === false ? "Unexplained: " + p.s.unexplainedText : (p.s.verdict === "reliable" ? "No repeated keys or unreadable values. " : "") + "The parts add up to the change. Unexplained: " + (p.s.unexplainedText || "0") }
                    Btn { readonly property int hidden: (p.res.checks || []).length - p.loud.slice(0, 2).length
                        visible: hidden > 0; implicitHeight: 26; Layout.topMargin: 2
                        text: p.allChecks ? "Show fewer checks" : "Show " + hidden + (hidden === 1 ? " more check" : " more checks"); onClicked: p.allChecks = !p.allChecks }
                }
            }
            T { Layout.fillWidth: true; Layout.maximumWidth: 1000; Layout.topMargin: 14; visible: !p.unreliable || p.gateOpen; wrapMode: Text.Wrap; text: p.s.sentence || ""; size: Theme.head; color: Theme.ink }
            T { visible: !!p.s.filtersText; Layout.fillWidth: true; Layout.topMargin: 4; text: "Filtered to " + p.s.filtersText; color: Theme.ink2; wrapMode: Text.Wrap }

            // Checks come before the explanation
            ColumnLayout {
                Layout.fillWidth: true; Layout.topMargin: 12; spacing: 8; visible: (p.shownChecks || []).length > 0
                Repeater { model: p.shownChecks
                    CheckRow { required property var modelData; check: modelData; canShow: true; Layout.fillWidth: true; onShow: p.res.select("check", modelData.id, "") } }
            }

            // Contributors
            GridLayout {
                id: contrib
                visible: !p.unreliable || p.gateOpen
                Layout.fillWidth: true; Layout.topMargin: 20
                columns: width > 860 ? 2 : 1; uniformCellWidths: true; columnSpacing: 40; rowSpacing: 26
                ColumnLayout {
                    Layout.fillWidth: true; Layout.preferredWidth: 10; Layout.leftMargin: -6; Layout.alignment: Qt.AlignTop; spacing: 6
                    T { text: "By kind of change"; strong: true; size: Theme.head; Layout.preferredHeight: 28; leftPadding: 6 }
                    Ledger { id: ledger; Layout.fillWidth: true; Layout.preferredHeight: implicitHeight; bridge: p.res.bridge || []; summary: p.s; selectedId: p.sel.kind === "class" ? p.sel.id : ""
                        onPicked: id => p.res.select("class", id, ""); onCleared: p.res.clearSelection() }
                }
                ColumnLayout {
                    visible: (p.res.dimensions || []).length > 0
                    Layout.fillWidth: true; Layout.preferredWidth: 10; Layout.alignment: Qt.AlignTop; spacing: 8
                    RowLayout { Layout.fillWidth: true; Layout.preferredHeight: 28; spacing: 12
                        T { text: "By category"; strong: true; size: Theme.head; leftPadding: 22; Layout.fillWidth: true }
                        Seg { visible: p.res.dimensions.length > 1 && p.res.dimensions.length < 5; name: "Category column"; value: p.res.dimension; model: (p.res.dimensions || []).map(d => ({ value: d.index, label: d.name })); onPicked: v => p.res.setDimension(v) }
                        Combo { visible: p.res.dimensions.length >= 5; name: "Category column"; textRole: "name"; model: p.res.dimensions; currentIndex: p.res.dimension; onActivated: i => p.res.setDimension(i) }
                        T { visible: p.res.dimensions.length === 1; text: p.res.dimensions.length ? p.res.dimensions[0].name : ""; color: Theme.ink2 } }
                    CategoryBars { id: cats; Layout.fillWidth: true; Layout.preferredHeight: Math.min(implicitHeight, Math.max(ledger.implicitHeight, 240)); rows: p.res.categories || []; selection: p.sel
                        onPicked: (k, comp) => p.res.select("category", k, comp); onCleared: p.res.clearSelection() }
                }
            }
            // Held back when the data cannot support it
            ColumnLayout {
                visible: p.unreliable && !p.gateOpen; Layout.topMargin: 26; Layout.fillWidth: true; Layout.maximumWidth: 620; spacing: 10
                T { text: "The breakdown is held back"; strong: true; size: Theme.head }
                T { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.ink2; text: "The problems above could make it point at the wrong records. Fix the files or the setup and run again, or look at it knowing it may mislead." }
                RowLayout { spacing: 8
                    Btn { text: "Show the breakdown anyway"; onClicked: p.gateOpen = true } }
            }
        }
    }

    // Ground: the evidence
    Rectangle {
        id: ground
        x: 0; width: parent.width; color: Theme.ground
        height: Math.max(190, Math.min(p.height - 260, p.height * p.split)); y: p.height - height
        Rectangle { width: parent.width; height: 1; color: Theme.line }
        Evidence { id: ev; held: p.unreliable && !p.gateOpen; anchors.fill: parent; anchors.topMargin: 4; onExportRows: p.askRows(p.sel.kind !== "all") }
        MouseArea { // drag to resize
            x: 0; y: -5; width: parent.width; height: 11; cursorShape: Qt.SplitVCursor; preventStealing: true
            onPositionChanged: m => { if (pressed) p.split = Math.max(.24, Math.min(.72, (p.height - mapToItem(p, 0, m.y).y) / p.height)) }
        }
    }

    RootLine {
        id: root
        anchors.fill: parent; z: 5
        property int tick: 0
        readonly property bool fromLedger: p.sel.kind === "class"
        readonly property bool fromCats: p.sel.kind === "category"
        function locate() {
            var item = fromLedger ? ledger : fromCats ? cats : null
            if (!item || !contrib.visible) { shown = false; return }
            var ly = item.rowY(p.sel.id); if (ly < 0) { shown = false; return }
            var a = item.mapToItem(p, 10.5, ly + 8)
            from = Qt.point(fromLedger ? 27 : a.x, Math.max(top.y, Math.min(a.y, ground.y - 14)))
            to = Qt.point(27, ground.y + 4 + 14 + 9)
            floorY = ground.y
            shown = a.y < ground.y + 60
        }
        color: fromLedger ? Theme.classColor(p.sel.id) : p.sel.component ? Theme.classColor(p.sel.component) : Theme.ink2
        Connections { target: top; function onContentYChanged() { root.locate() } }
        Connections { target: cats; function onScrollYChanged() { root.locate() } }
        Connections { target: ground; function onYChanged() { root.locate() } }
        Connections { target: p; function onWidthChanged() { Qt.callLater(root.locate) } function onAllChecksChanged() { Qt.callLater(root.locate) }
            function onSelChanged() { Qt.callLater(function() { root.locate(); if (root.shown) root.play() }) } }
    }
    Keys.onEscapePressed: p.res.clearSelection()
}
