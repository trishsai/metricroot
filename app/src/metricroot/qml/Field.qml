import QtQuick
import QtQuick.Controls.Basic
TextField {
    id: f
    property string iconName
    property string name: placeholderText
    implicitHeight: 28; implicitWidth: 180
    leftPadding: iconName ? 30 : 10; rightPadding: 10; topPadding: 0; bottomPadding: 0
    verticalAlignment: TextInput.AlignVCenter
    font.family: Theme.text; font.pixelSize: Theme.body
    color: Theme.ink; placeholderTextColor: Theme.ink3; selectByMouse: true
    selectionColor: Theme.focus; selectedTextColor: Theme.dark ? "#10242f" : "#ffffff"
    Accessible.name: name
    background: Rectangle { radius: Theme.rControl; color: Theme.raised; border.width: f.activeFocus ? 2 : 1; border.color: f.activeFocus ? Theme.focus : Theme.dark ? Theme.lineStrong : "#b9c8d0"
        Icon { visible: !!f.iconName; name: f.iconName; x: 9; anchors.verticalCenter: parent.verticalCenter; size: 14; color: Theme.ink3 } }
}
