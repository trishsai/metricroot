import QtQuick
import QtQuick.Controls.Basic
ToolTip {
    id: tip
    delay: 500; padding: 7; leftPadding: 10; rightPadding: 10
    contentItem: T { text: tip.text; color: Theme.dark ? "#10242f" : "#ffffff"; size: Theme.small }
    background: Rectangle { radius: 6; color: Theme.dark ? "#e8eff2" : "#14303e" }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.dur(90) } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.dur(60) } }
}
