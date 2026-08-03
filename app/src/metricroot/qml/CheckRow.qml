import QtQuick
import QtQuick.Layouts
// A data-quality finding, in plain words, with a way to its rows.
Rectangle {
    id: r
    property var check: ({})
    property bool canShow: false
    signal show()
    readonly property string sev: check.severity || "info"
    implicitHeight: g.implicitHeight + 16
    radius: 9
    color: sev === "critical" ? Theme.critFill : sev === "caution" ? Theme.warnFill : "transparent"
    border.width: 1; border.color: sev === "critical" ? Theme.critLine : sev === "caution" ? Theme.warnLine : Theme.line
    Accessible.role: Accessible.StaticText; Accessible.name: sev + ": " + check.title + ". " + check.detail
    RowLayout {
        id: g
        x: 12; y: 8; width: parent.width - 24; spacing: 10
        Icon { name: r.sev === "critical" ? "stop" : r.sev === "caution" ? "warn" : "info"; color: Theme.sevMark(r.sev); Layout.alignment: Qt.AlignTop; Layout.topMargin: 1 }
        ColumnLayout { spacing: 2; Layout.fillWidth: true
            T { Layout.fillWidth: true; wrapMode: Text.Wrap; text: r.check.title || ""; font.weight: Font.Medium; color: r.sev === "info" ? Theme.ink : Theme.sevInk(r.sev) }
            T { Layout.fillWidth: true; wrapMode: Text.Wrap; visible: !!text; text: r.check.detail || ""; size: Theme.small; color: Theme.ink2 } }
        Btn { visible: r.canShow && r.check.hasRows === true; text: "Show rows"; implicitHeight: 26; onClicked: r.show(); Accessible.name: "Show rows for " + r.check.title }
    }
}
