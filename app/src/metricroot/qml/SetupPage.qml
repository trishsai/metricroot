import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Item {
    id: page
    readonly property var su: app.setup
    readonly property bool bothReady: su.earlier.state === "ready" && su.later.state === "ready"
    readonly property bool anyReady: su.earlier.state === "ready" || su.later.state === "ready"
    readonly property bool wide: width > 1010
    property bool previews: false
    property string find: ""
    readonly property var allRows: su.rows || []
    readonly property bool manyRows: allRows.length > 14
    readonly property var laterNames: ["Not in later file"].concat(su.later.columns ? su.later.columns.map(c => c.name) : [])
    // Positions, not copies, so that ticking a box updates rows in place
    readonly property var shown: {
        var q = manyRows ? find.trim().toLowerCase() : "", out = []
        for (var i = 0; i < allRows.length; i++) { var r = allRows[i]; if (!q || (r.earlier + " " + r.later).toLowerCase().indexOf(q) >= 0) out.push(i) }
        return out
    }
    onBothReadyChanged: if (!bothReady) find = ""

    Flickable {
        id: fl
        anchors.fill: parent; contentHeight: body.implicitHeight + 64; clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: Bar {}
        ColumnLayout {
            id: body
            x: 32; y: 24; width: Math.min(fl.width - 64, 1240); spacing: 0

            RowLayout {
                Layout.fillWidth: true; spacing: 16
                ColumnLayout { spacing: 4; Layout.fillWidth: true
                    T { text: page.su.canUseLastLater === true ? "Run “" + page.su.name + "” on new files" : "Compare two versions of a dataset"; Layout.fillWidth: true; figure: true; strong: true; size: Theme.title }
                    T { text: page.su.canUseLastLater === true ? "Your columns, measure, categories and filters are kept. Check them once the files are in." : "Files stay on this computer. Metricroot keeps an untouched copy of each so the result can be reproduced."; color: Theme.ink2; Layout.fillWidth: true; wrapMode: Text.Wrap }
                }
                Btn { visible: page.bothReady; iconName: "swap"; text: "Swap files"; tip: "Make the later file the earlier one"; onClicked: page.su.swapFiles(); Layout.alignment: Qt.AlignTop }
                Btn { visible: page.su.canUseLastLater === true && page.su.earlier.state === "empty"; text: "Use last later file as earlier"; onClicked: page.su.useLastLater(); Layout.alignment: Qt.AlignTop }
            }

            RowLayout {
                Layout.fillWidth: true; Layout.topMargin: 24; spacing: 16; uniformCellSizes: true
                FileSlot { id: fe; side: "earlier"; file: page.su.earlier; showPreview: page.previews; onShowPreviewChanged: page.previews = showPreview; Layout.fillWidth: true; Layout.fillHeight: true; onPicked: f => page.su.setFile("earlier", f) }
                FileSlot { id: fl2; side: "later"; file: page.su.later; showPreview: page.previews; onShowPreviewChanged: page.previews = showPreview; Layout.fillWidth: true; Layout.fillHeight: true; onPicked: f => page.su.setFile("later", f) }
            }

            GridLayout {
                visible: page.bothReady
                Layout.fillWidth: true; Layout.topMargin: 32
                columns: page.wide ? 2 : 1; columnSpacing: 32; rowSpacing: 28

                // Columns
                ColumnLayout {
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; spacing: 0
                    RowLayout { Layout.fillWidth: true; Layout.preferredHeight: 28
                        T { text: "Columns"; strong: true; size: Theme.head; Layout.fillWidth: true }
                        T { visible: page.manyRows && page.find !== ""; text: page.shown.length + " of " + page.allRows.length; color: Theme.ink2; size: Theme.small }
                        Field { visible: page.manyRows; iconName: "search"; placeholderText: "Find a column"; text: page.find; onTextEdited: page.find = text; Keys.onEscapePressed: page.find = "" } }
                    T { visible: page.shown.length === 0; text: "No column matches “" + page.find + "”."; color: Theme.ink2; Layout.topMargin: 12 }
                    T { text: "Check that each pair means the same thing, then choose how to use it."; color: Theme.ink2; Layout.topMargin: 3; Layout.fillWidth: true }
                    RowLayout {
                        Layout.fillWidth: true; Layout.topMargin: 14; spacing: 0
                        T { text: "Earlier"; size: Theme.small; color: Theme.ink3; Layout.preferredWidth: colsBox.nameW; leftPadding: 12 }
                        T { text: "Later"; size: Theme.small; color: Theme.ink3; Layout.preferredWidth: colsBox.nameW; leftPadding: 10 }
                        Repeater { model: [["Match on", "Identifies a record in both files"], ["Measure", "The number that changed"], ["Group by", "Categories to break the change into"]]
                            T { id: hh; required property var modelData; text: modelData[0]; size: Theme.small; color: Theme.ink3; horizontalAlignment: Text.AlignHCenter; Layout.preferredWidth: 76
                                HoverHandler { id: hv }
                                Tip { text: hh.modelData[1]; visible: hv.hovered } } }
                    }
                    Rectangle {
                        id: colsBox
                        readonly property real nameW: (width - 3 * 76 - 4) / 2
                        Layout.fillWidth: true; Layout.topMargin: 6; implicitHeight: rowsCol.implicitHeight + 2; radius: Theme.rPanel; color: Theme.ground; border.width: 1; border.color: Theme.line
                        Column {
                            id: rowsCol; x: 1; y: 1; width: parent.width - 2
                            Repeater { model: page.shown.length
                                Item {
                                    id: mr
                                    required property int index
                                    readonly property var modelData: page.allRows[page.shown[index]] || ({})
                                    readonly property bool paired: !!modelData.earlier && !!modelData.later
                                    width: rowsCol.width; height: Math.max(52, rl.implicitHeight + 14)
                                    Rectangle { visible: mr.index > 0; width: parent.width; height: 1; color: Theme.line }
                                    RowLayout {
                                        id: rl
                                        anchors.verticalCenter: parent.verticalCenter; width: parent.width; spacing: 0
                                        ColumnLayout {
                                            Layout.preferredWidth: colsBox.nameW - 12; Layout.maximumWidth: colsBox.nameW - 12; Layout.leftMargin: 12; spacing: 2
                                            T { Layout.fillWidth: true; text: mr.modelData.earlier || "Not in earlier file"; font.weight: mr.modelData.earlier ? Font.Medium : Font.Normal; color: mr.modelData.earlier ? Theme.ink : Theme.ink3 }
                                            T { Layout.fillWidth: true; visible: !!mr.modelData.earlier; size: Theme.micro; color: Theme.ink3; text: [mr.modelData.earlierTypeLabel, mr.modelData.earlierNullText, mr.modelData.earlierSamples ? "e.g. " + mr.modelData.earlierSamples : ""].filter(x => !!x).join(", ") }
                                        }
                                        ColumnLayout {
                                            Layout.preferredWidth: colsBox.nameW; Layout.maximumWidth: colsBox.nameW; spacing: 0
                                            Combo {
                                                visible: !!mr.modelData.earlier; subtle: true; Layout.fillWidth: true; implicitHeight: 24
                                                name: "Later column for " + mr.modelData.earlier; model: page.laterNames
                                                currentIndex: mr.modelData.later ? page.laterNames.indexOf(mr.modelData.later) : 0
                                                onActivated: i => page.su.setMapping(mr.modelData.earlier, i === 0 ? "" : page.laterNames[i])
                                            }
                                            T { visible: !mr.modelData.earlier; leftPadding: 10; text: mr.modelData.later || ""; font.weight: Font.Medium; Layout.fillWidth: true }
                                            T { Layout.fillWidth: true; leftPadding: 10; size: Theme.micro; wrapMode: mr.modelData.note ? Text.Wrap : Text.NoWrap
                                                color: mr.modelData.note && mr.modelData.noteSeverity !== "info" ? Theme.sevInk(mr.modelData.noteSeverity) : Theme.ink3
                                                text: mr.modelData.note || (mr.modelData.matchKind === "guessed" ? "Matched by likeness. Check this pair." : [mr.modelData.laterTypeLabel, mr.modelData.laterNullText].filter(x => !!x).join(", ")) }
                                        }
                                        Tick { on: mr.modelData.isKey === true; enabled: mr.paired; Accessible.name: "Match on " + mr.modelData.earlier; onClicked: page.su.toggleKey(mr.modelData.index) }
                                        Tick { round: true; on: mr.modelData.isMetric === true && page.su.metricKind === "sum"; enabled: mr.paired && mr.modelData.canBeMetric === true; Accessible.name: "Measure " + mr.modelData.earlier; tip: enabled || !mr.paired ? "" : "Not a numeric column"; onClicked: page.su.setMetricColumn(mr.modelData.index) }
                                        Tick { on: mr.modelData.isCategory === true; enabled: mr.paired; Accessible.name: "Group by " + mr.modelData.earlier; onClicked: page.su.toggleCategory(mr.modelData.index) }
                                    }
                                }
                            }
                        }
                    }
                }

                // The comparison in words
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop; Layout.fillWidth: !page.wide; Layout.preferredWidth: 340; Layout.maximumWidth: page.wide ? 340 : 100000; spacing: 0
                    T { text: "This comparison"; strong: true; size: Theme.head }
                    T { text: "Name"; size: Theme.small; color: Theme.ink2; Layout.topMargin: 16 }
                    Field { id: nm; Layout.fillWidth: true; Layout.topMargin: 5; name: "Comparison name"; text: page.su.name; onEditingFinished: page.su.setName(text) }

                    T { text: "Measure"; size: Theme.small; color: Theme.ink2; Layout.topMargin: 16 }
                    Seg { Layout.topMargin: 5; name: "Measure"; value: page.su.metricKind; model: [{ value: "sum", label: "Sum of a column" }, { value: "count", label: "Count of records" }]; onPicked: v => page.su.setMetricKind(v) }

                    GridLayout {
                        columns: 2; columnSpacing: 14; rowSpacing: 7; Layout.topMargin: 16; Layout.fillWidth: true
                        T { text: "Comparing"; color: Theme.ink3 } T { Layout.fillWidth: true; text: page.su.metricLabel || "Not chosen"; font.weight: Font.Medium }
                        T { text: "Match on"; color: Theme.ink3 } T { Layout.fillWidth: true; text: page.su.keyLabel || "Not chosen"; font.weight: Font.Medium }
                        T { text: "Group by"; color: Theme.ink3; Layout.alignment: Qt.AlignTop } T { Layout.fillWidth: true; wrapMode: Text.Wrap; text: page.su.categoryLabels && page.su.categoryLabels.length ? page.su.categoryLabels.join(", ") : "Nothing yet"; font.weight: Font.Medium }
                        T { visible: page.su.metricKind === "sum"; text: "Numbers"; color: Theme.ink3 }
                        Combo { visible: page.su.metricKind === "sum"; name: "How numbers are written"; Layout.fillWidth: true; textRole: "label"
                            readonly property var opts: [{ v: "auto", label: "Detect automatically" }, { v: "1,234.56", label: "1,234.56" }, { v: "1.234,56", label: "1.234,56" }]
                            model: opts; currentIndex: Math.max(0, opts.findIndex(o => o.v === page.su.numberStyle)); onActivated: i => page.su.setNumberStyle(opts[i].v) }
                    }

                    FilterEditor { Layout.fillWidth: true; Layout.topMargin: 18 }

                    RowLayout { Layout.topMargin: 22; spacing: 8
                        T { text: "Before you run"; strong: true }
                        Spinner { visible: page.su.preflightBusy; implicitWidth: 14 } }
                    ColumnLayout {
                        Layout.fillWidth: true; Layout.topMargin: 8; spacing: 8
                        Repeater { model: page.su.checks
                            CheckRow { required property var modelData; check: modelData; Layout.fillWidth: true } }
                        RowLayout { visible: page.su.checks.length === 0 && !page.su.preflightBusy; spacing: 8
                            Icon { name: "ok"; color: Theme.cNew } T { text: "No problems found in the chosen columns."; color: Theme.ink2 } }
                    }
                    Btn { kind: "primary"; text: "Compare"; Layout.fillWidth: true; implicitHeight: 36; Layout.topMargin: 18; enabled: page.su.canRun && !app.busy; onClicked: page.su.run() }
                    T { visible: !page.su.canRun && !!text; text: page.su.blockedReason; color: Theme.ink2; size: Theme.small; wrapMode: Text.Wrap; Layout.fillWidth: true; Layout.topMargin: 8 }
                }
            }

            // Before files are ready
            ColumnLayout {
                visible: !page.bothReady; Layout.topMargin: 32; Layout.fillWidth: true; spacing: 10
                T { visible: page.anyReady; text: page.su.earlier.state === "ready" ? "Now add the later file." : "Now add the earlier file."; strong: true }
                T { Layout.fillWidth: true; Layout.maximumWidth: 640; wrapMode: Text.Wrap; color: Theme.ink2
                    text: "Both files should be versions of the same table, with one column that identifies each record, such as an order number. Column names can differ." }
                RowLayout { spacing: 8; Layout.topMargin: 4
                    Btn { text: "Open the sample instead"; onClicked: app.openSample() } }
            }
        }
    }
    Shortcut { sequences: ["Ctrl+Return"]; enabled: page.visible && page.su.canRun; onActivated: page.su.run() }
}
