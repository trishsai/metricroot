import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Rectangle {
    id: sb
    color: Theme.side
    signal settings(Item at)
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 12; anchors.topMargin: 18; spacing: 0
        RowLayout { Layout.leftMargin: 6; spacing: 9
            Mark { size: 21 }
            T { text: "Metricroot"; figure: true; strong: true; size: 15 } }
        Btn { Layout.fillWidth: true; Layout.topMargin: 20; iconName: "plus"; text: "New comparison"; onClicked: app.newComparison() }
        T { text: "Comparisons"; size: Theme.small; color: Theme.ink3; Layout.topMargin: 22; Layout.leftMargin: 8; Layout.bottomMargin: 4 }
        ListView {
            id: lv
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; model: app.library; spacing: 1; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Bar {}
            delegate: AbstractButton {
                id: d
                required property string comparisonId
                required property string name
                required property string metricText
                required property string deltaText
                required property string verdict
                required property string whenText
                required property bool isSample
                required property int index
                readonly property bool cur: app.currentId === comparisonId && app.page !== "setup"
                width: lv.width; height: 50; focusPolicy: Qt.StrongFocus
                Accessible.name: name + ", " + metricText + " " + deltaText + (cur ? ", open" : "")
                onClicked: app.openComparison(comparisonId)
                Keys.onReturnPressed: clicked()
                Keys.onDeletePressed: if (!isSample) sb.askDelete(comparisonId, name)
                background: Rectangle { radius: Theme.rControl; color: d.cur ? (Theme.dark ? "#1b2d38" : "#ffffff") : d.hovered ? Theme.hover : "transparent"; FocusRing { target: d; anchors.margins: -1 } }
                contentItem: Item {
                    T { x: 8; y: 8; width: parent.width - 40; text: d.name; font.weight: Font.Medium }
                    T { x: 8; y: 26; width: parent.width - 20; size: Theme.small; color: Theme.ink2; text: d.deltaText ? d.deltaText + ", " + (d.isSample ? "sample" : d.whenText) : "Not run yet" }
                }
                Btn { id: mb; kind: "quiet"; iconName: "more"; implicitHeight: 24; anchors.right: parent.right; anchors.rightMargin: 4; y: 5; Accessible.name: "Actions for " + d.name
                    opacity: d.hovered || mb.hovered || visualFocus || mn.visible ? 1 : 0; onClicked: mn.popup(mb, 0, mb.height + 2)
                    Pop { id: mn
                        PopItem { text: "Run on new files"; onTriggered: app.rerun(d.comparisonId) }
                        PopItem { text: "Rename"; onTriggered: sb.askRename(d.comparisonId, d.name) }
                        PopItem { text: "Delete"; onTriggered: sb.askDelete(d.comparisonId, d.name) } } }
            }
            T { visible: lv.count === 0; width: lv.width - 16; x: 8; wrapMode: Text.Wrap; color: Theme.ink2; size: Theme.small; text: "Comparisons you run are saved here." }
        }
        RowLayout { Layout.fillWidth: true
            Btn { id: gb; kind: "quiet"; iconName: "gear"; text: "Appearance"; onClicked: sb.settings(gb) }
            Item { Layout.fillWidth: true } }
    }
    signal askRename(string id, string name)
    signal askDelete(string id, string name)
}
