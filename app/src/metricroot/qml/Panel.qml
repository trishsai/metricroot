import QtQuick
import QtQuick.Effects
Item {
    Rectangle { id: r; anchors.fill: parent; radius: 10; color: Theme.raised; border.width: 1; border.color: Theme.line; visible: false }
    MultiEffect { source: r; anchors.fill: r; shadowEnabled: true; shadowBlur: .7; shadowVerticalOffset: 6; shadowColor: Theme.dark ? "#99000000" : "#2e10242f"; autoPaddingEnabled: true }
}
