import QtQuick
import QtQuick.Layouts
ColumnLayout {
    id: f
    property bool adding: false
    readonly property var su: app.setup
    readonly property var cols: su.rows.filter(r => !!r.earlier && !!r.later).map(r => r.earlier)
    readonly property var ops: adding && col.currentIndex >= 0 ? su.filterOps(cols[col.currentIndex]) : []
    readonly property var op: opBox.currentIndex >= 0 ? ops[opBox.currentIndex] : null
    function add() { if (!op) return; su.addFilter(cols[col.currentIndex], op.op, op.needsValue === false ? "" : val.text); val.text = ""; adding = false }
    spacing: 8
    RowLayout { Layout.fillWidth: true
        T { text: "Filters"; strong: true; Layout.fillWidth: true }
        Btn { visible: !f.adding; kind: "quiet"; iconName: "plus"; text: "Add"; implicitHeight: 24; Layout.rightMargin: -10; Accessible.name: "Add a filter"; onClicked: f.adding = true } }
    T { visible: !f.adding && f.su.filters.length === 0; text: "All records are included."; color: Theme.ink2 }
    Repeater { model: f.su.filters
        RowLayout { required property var modelData; required property int index; Layout.fillWidth: true
            T { Layout.fillWidth: true; text: modelData.column + " " + (modelData.opLabel || modelData.op) + (modelData.value !== undefined && modelData.value !== "" ? " " + modelData.value : ""); font.weight: Font.Medium }
            Btn { kind: "quiet"; iconName: "close"; implicitHeight: 24; tip: "Remove filter"; onClicked: f.su.removeFilter(index) } } }
    GridLayout {
        visible: f.adding; columns: 2; Layout.fillWidth: true; columnSpacing: 8; rowSpacing: 8
        Combo { id: col; name: "Filter column"; model: f.cols; currentIndex: 0; Layout.fillWidth: true; Layout.preferredWidth: 10 }
        Combo { id: opBox; name: "Condition"; textRole: "label"; model: f.ops; currentIndex: 0; Layout.fillWidth: true; Layout.preferredWidth: 10 }
        Field { id: val; visible: !f.op || f.op.needsValue !== false; Layout.columnSpan: 2; Layout.fillWidth: true; placeholderText: f.op && f.op.op === "in" ? "Values, separated by commas" : "Value"; onAccepted: f.add() }
        Btn { text: "Add filter"; enabled: !!f.op && (f.op.needsValue === false || val.text.length > 0); onClicked: f.add() }
        Btn { kind: "quiet"; text: "Cancel"; onClicked: f.adding = false }
    }
}
