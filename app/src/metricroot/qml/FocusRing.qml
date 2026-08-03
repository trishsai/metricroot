import QtQuick
Rectangle {
    property Item target: parent
    property bool on: target ? target.visualFocus === true : false
    anchors.fill: parent; anchors.margins: -3
    radius: Theme.rControl + 3; color: "transparent"
    border.width: 2; border.color: Theme.focus; visible: on
}
