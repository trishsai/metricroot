import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
// One side of the comparison: empty drop target, reading, error, or a file summary.
Item {
    id: s
    property string side                // "earlier" | "later"
    property var file: ({ state: "empty" })
    property bool showPreview: false
    readonly property string st: file ? file.state : "empty"
    readonly property string title: side === "earlier" ? "Earlier file" : "Later file"
    signal picked(url file)
    implicitHeight: col.implicitHeight + 32
    Accessible.role: Accessible.Grouping; Accessible.name: title

    Rectangle {
        anchors.fill: parent; radius: Theme.rPanel
        color: drop.containsDrag ? Theme.selected : Theme.ground
        border.width: drop.containsDrag ? 2 : 1
        border.color: drop.containsDrag ? Theme.focus : s.st === "error" ? Theme.critLine : Theme.line
    }
    DropArea {
        id: drop; anchors.fill: parent; keys: ["text/uri-list"]
        onDropped: d => { if (d.hasUrls && d.urls.length) { s.picked(d.urls[0]); d.accept() } }
    }
    FileDialog { id: dlg; title: "Choose the " + s.title.toLowerCase(); nameFilters: ["Data files (*.csv *.tsv *.txt *.parquet *.xlsx)", "All files (*)"]; onAccepted: s.picked(selectedFile) }

    ColumnLayout {
        id: col
        x: 16; y: 16; width: parent.width - 32; spacing: 0
        RowLayout {
            Layout.fillWidth: true; spacing: 10
            T { text: s.title; strong: true; Layout.fillWidth: true }
            Btn { visible: s.st === "ready"; kind: "quiet"; text: "Replace"; implicitHeight: 24; Layout.rightMargin: -10; onClicked: dlg.open(); Accessible.name: "Replace the " + s.title.toLowerCase() }
        }
        // Empty
        ColumnLayout {
            visible: s.st === "empty"; Layout.fillWidth: true; Layout.topMargin: 14; Layout.bottomMargin: 8; spacing: 12
            T { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.ink2
                text: s.side === "earlier" ? "Drop last week’s export here, or whichever version came first." : "Drop this week’s export here, or whichever version came second." }
            RowLayout { spacing: 12
                Btn { text: "Choose file"; iconName: "file"; onClicked: dlg.open(); Accessible.name: "Choose the " + s.title.toLowerCase() }
                T { text: "CSV, Parquet or .xlsx"; size: Theme.small; color: Theme.ink3 }
            }
        }
        // Loading
        RowLayout {
            visible: s.st === "loading"; Layout.topMargin: 18; Layout.bottomMargin: 26; spacing: 10; Layout.fillWidth: true
            Spinner {}
            T { Layout.fillWidth: true; text: "Reading " + (s.file.fileName || "file"); color: Theme.ink2; elide: Text.ElideMiddle }
        }
        // Error
        ColumnLayout {
            visible: s.st === "error"; Layout.fillWidth: true; Layout.topMargin: 12; spacing: 6
            RowLayout { spacing: 8; Layout.fillWidth: true
                Icon { name: "stop"; color: Theme.critMark }
                T { Layout.fillWidth: true; strong: true; color: Theme.critInk; wrapMode: Text.Wrap; text: s.file.error ? s.file.error.title : "This file can’t be read" } }
            T { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.ink2; text: s.file.error ? s.file.error.detail : "" }
            Btn { Layout.topMargin: 6; text: "Choose another file"; onClicked: dlg.open() }
        }
        // Ready
        ColumnLayout {
            visible: s.st === "ready"; Layout.fillWidth: true; Layout.topMargin: 6; spacing: 8
            T { Layout.fillWidth: true; text: s.file.fileName || ""; size: Theme.head; font.weight: Font.Medium; elide: Text.ElideMiddle }
            Flow { Layout.fillWidth: true; spacing: 16
                Repeater {
                    model: s.st === "ready" ? [s.file.rowText, s.file.columnCount + (s.file.columnCount === 1 ? " column" : " columns"), s.file.format, s.file.sizeText].concat(s.file.format === "CSV" && s.file.encoding ? [s.file.encoding] : []) : []
                    T { required property var modelData; text: modelData || ""; visible: !!text; size: Theme.small; color: Theme.ink2 }
                }
            }
            RowLayout {
                spacing: 8
                Combo { visible: !!s.file.sheets && s.file.sheets.length > 1; name: "Sheet"; model: s.file.sheets || []
                    currentIndex: s.file.sheets ? s.file.sheets.indexOf(s.file.sheet) : -1
                    onActivated: i => app.setup.setSheet(s.side, s.file.sheets[i]) }
                Btn { kind: "quiet"; implicitHeight: 24; text: s.showPreview ? "Hide first rows" : "Show first rows"; Layout.leftMargin: -12; onClicked: s.showPreview = !s.showPreview }
            }
        }
        // Preview
        Item {
            visible: s.st === "ready" && s.showPreview; Layout.fillWidth: true; Layout.topMargin: 6
            implicitHeight: 26 * ((s.file.previewRows ? s.file.previewRows.length : 0) + 1) + 12
            Flickable {
                anchors.fill: parent; clip: true; contentWidth: grid.width; boundsBehavior: Flickable.StopAtBounds
                ScrollBar.horizontal: Bar {}
                Row {
                    id: grid
                    Repeater {
                        model: s.st === "ready" ? s.file.previewHeaders : []
                        Column {
                            id: pc
                            required property int index
                            required property string modelData
                            readonly property bool num: { var c = s.file.columns ? s.file.columns[index] : null; return !!c && (c.type === "integer" || c.type === "decimal") }
                            width: Math.min(180, Math.max(70, hd.implicitWidth + 24))
                            T { id: hd; height: 26; width: parent.width; rightPadding: 14; text: pc.modelData; size: Theme.small; color: Theme.ink3; horizontalAlignment: pc.num ? Text.AlignRight : Text.AlignLeft }
                            Repeater { model: s.file.previewRows || []
                                T { required property var modelData; height: 26; width: pc.width; rightPadding: 14; size: Theme.small; horizontalAlignment: pc.num ? Text.AlignRight : Text.AlignLeft
                                    readonly property var v: modelData[pc.index]; text: v === null || v === undefined || v === "" ? "blank" : v; color: text === "blank" ? Theme.ink3 : Theme.ink } }
                        }
                    }
                }
            }
        }
    }
}
