import QtQuick
import QtQuick.Controls.Basic
ComboBox {
    id: c
    property string name
    property bool subtle: false
    property string placeholder: "Choose"
    implicitHeight: 28; implicitWidth: 160
    font.family: Theme.text; font.pixelSize: Theme.body
    Accessible.name: name
    contentItem: T { leftPadding: 10; rightPadding: 24; text: c.currentIndex >= 0 && c.displayText ? c.displayText : c.placeholder; color: c.currentIndex >= 0 && c.displayText ? Theme.ink : Theme.ink3 }
    indicator: Icon { x: c.width - 20; y: (c.height - 12) / 2; name: "chevron"; size: 12; color: Theme.ink3 }
    background: Rectangle { radius: Theme.rControl; color: c.subtle ? (c.hovered ? Theme.hover : "transparent") : Theme.raised
        border.width: c.subtle && !c.hovered ? 0 : 1; border.color: c.subtle ? Theme.line : Theme.dark ? Theme.lineStrong : "#b9c8d0"
        FocusRing { target: c } }
    delegate: ItemDelegate {
        id: d
        required property var modelData
        required property int index
        width: ListView.view.width; height: 28; highlighted: c.highlightedIndex === index
        contentItem: T { text: c.textRole ? d.modelData[c.textRole] : d.modelData; leftPadding: 4 }
        background: Rectangle { radius: 5; color: d.highlighted ? Theme.selected : "transparent" }
    }
    popup: Popup {
        y: c.height + 4; width: Math.max(c.width, 180); padding: 5
        implicitHeight: Math.min(contentItem.implicitHeight + 10, 320)
        contentItem: ListView { clip: true; implicitHeight: contentHeight; model: c.popup.visible ? c.delegateModel : null; currentIndex: c.highlightedIndex
            ScrollBar.vertical: Bar {} }
        background: Panel {}
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.dur(110) } }
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.dur(70) } }
    }
}
