import QtQuick
import QtQuick.Controls.Basic
// Menu in the app's own style. Use MenuItem children through PopItem.
Menu {
    id: m
    padding: 5; implicitWidth: 230; overlap: 0
    background: Panel { implicitWidth: 230 }
    enter: Transition { ParallelAnimation {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.dur(130); easing.type: Easing.OutCubic }
        NumberAnimation { property: "scale"; from: Theme.reduceMotion ? 1 : .97; to: 1; duration: Theme.dur(130); easing.type: Easing.OutCubic } } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.dur(80) } }
}
