import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
ApplicationWindow {
    id: win
    width: 1360; height: 880; minimumWidth: 980; minimumHeight: 660
    visible: true; title: "Metricroot"; color: Theme.page
    readonly property bool sideOpen: app.settings.sidebar !== false && width >= 1120 || forceSide
    property bool forceSide: false

    Binding { target: Theme; property: "mode"; value: app.settings.theme || "system" }
    Binding { target: Theme; property: "reduceMotion"; value: app.settings.motion === "reduced" || (app.settings.motion !== "full" && app.systemReducedMotion) }
    FontLoader { source: "../assets/fonts/Archivo-Regular.ttf" }
    FontLoader { source: "../assets/fonts/Archivo-Medium.ttf" }
    FontLoader { source: "../assets/fonts/Archivo-SemiBold.ttf" }
    FontLoader { source: "../assets/fonts/ArchivoExpanded-Medium.ttf" }
    FontLoader { source: "../assets/fonts/ArchivoExpanded-SemiBold.ttf" }

    menuBar: MenuBar {
        Menu { title: "File"
            Action { text: "New Comparison"; shortcut: StandardKey.New; onTriggered: app.newComparison() }
            Action { text: "Run on New Files"; shortcut: "Ctrl+R"; enabled: app.page === "result"; onTriggered: app.rerun(app.currentId) }
            Action { text: "Open Sample"; onTriggered: app.openSample() }
            MenuSeparator {}
            Action { text: "Export Report…"; shortcut: "Ctrl+E"; enabled: app.page === "result"; onTriggered: if (page.item && page.item.askReport) page.item.askReport() }
            Action { text: "Export All Rows…"; shortcut: "Ctrl+Shift+E"; enabled: app.page === "result"; onTriggered: if (page.item && page.item.askRows) page.item.askRows(false) }
        }
        Menu { title: "View"
            Action { text: win.sideOpen ? "Hide Comparisons" : "Show Comparisons"; shortcut: "Ctrl+Alt+S"; onTriggered: win.toggleSide() }
            Action { text: "Find in Rows"; shortcut: StandardKey.Find; enabled: app.page === "result"; onTriggered: if (page.item && page.item.focusSearch) page.item.focusSearch() }
            Action { text: "Show All Changes"; shortcut: "Ctrl+0"; enabled: app.page === "result"; onTriggered: app.result.clearSelection() }
        }
        Menu { title: "Help"
            Action { text: "User Guide"; onTriggered: app.openUrl(Qt.resolvedUrl("../assets/help/user-guide.html")) }
            Action { text: "Licences"; onTriggered: app.openUrl(Qt.resolvedUrl("../assets/help/licences.html")) }
        }
    }
    function toggleSide() { if (width < 1120) forceSide = !forceSide; else { forceSide = false; app.setSetting("sidebar", !(app.settings.sidebar !== false)) } }

    Sidebar {
        id: side
        width: 226; height: parent.height; x: win.sideOpen ? 0 : -width; z: 2; visible: x > -width
        Behavior on x { NumberAnimation { duration: Theme.dur(200); easing.type: Easing.OutCubic } }
        onSettings: at => { var q = at.mapToItem(win.contentItem, 0, 0); look.x = q.x; look.y = q.y - look.height - 6; look.open() }
        onAskRename: (id, name) => { ren.cid = id; renF.text = name; ren.open() }
        onAskDelete: (id, name) => { del.cid = id; del.cname = name; del.open() }
    }
    Item {
        id: content
        x: side.x + side.width; width: parent.width - x; height: parent.height
        Loader { id: page; anchors.fill: parent; focus: true
            sourceComponent: app.page === "result" ? resultC : setupC
            onLoaded: { item.opacity = Theme.reduceMotion ? 1 : 0; fade.target = item; fade.restart() }
            NumberAnimation { id: fade; property: "opacity"; to: 1; duration: Theme.dur(180); easing.type: Easing.OutCubic } }
        Component { id: resultC; ResultPage {} }
        Component { id: setupC; SetupPage {} }

        // Working
        Rectangle { visible: app.busy; anchors.fill: parent; color: Theme.page; opacity: .72; MouseArea { anchors.fill: parent; hoverEnabled: true } }
        Item { visible: app.busy; anchors.centerIn: parent; width: bz.implicitWidth + 40; height: 56
            Panel { anchors.fill: parent }
            RowLayout { id: bz; anchors.centerIn: parent; spacing: 12
                Spinner {} T { text: app.busyText || "Working" } Btn { text: "Cancel"; implicitHeight: 28; onClicked: app.cancel() } } }
    }

    // News that happened out of sight
    Item {
        id: toast
        property string kind; property string head; property string body; property string path
        property bool on: false
        z: 20; width: Math.min(460, win.width - 60); height: tc.implicitHeight + 28
        x: content.x + (content.width - width) / 2; y: win.contentItem.height - height - 20 + (on || Theme.reduceMotion ? 0 : 12)
        opacity: on ? 1 : 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.dur(160) } }
        Behavior on y { NumberAnimation { duration: Theme.dur(200); easing.type: Easing.OutCubic } }
        Accessible.role: Accessible.AlertMessage; Accessible.name: head + ". " + body
        Panel { anchors.fill: parent }
        RowLayout { id: tc; x: 16; y: 14; width: parent.width - 28; spacing: 11
            Icon { name: toast.kind === "error" ? "stop" : toast.kind === "success" ? "ok" : "info"; color: toast.kind === "error" ? Theme.critMark : toast.kind === "success" ? Theme.cNew : Theme.ink2; Layout.alignment: Qt.AlignTop }
            ColumnLayout { spacing: 2; Layout.fillWidth: true
                T { text: toast.head; font.weight: Font.Medium; Layout.fillWidth: true; wrapMode: Text.Wrap }
                T { visible: !!toast.body; text: toast.body; color: Theme.ink2; Layout.fillWidth: true; wrapMode: Text.Wrap } }
            Btn { visible: !!toast.path; text: Qt.platform.os === "osx" ? "Show in Finder" : "Show in folder"; onClicked: app.revealPath(toast.path) }
            Btn { kind: "quiet"; iconName: "close"; tip: "Dismiss"; onClicked: toast.on = false } }
        Timer { id: tt; interval: toast.kind === "error" ? 12000 : 7000; onTriggered: toast.on = false }
        Connections { target: app; function onNotice(kind, title, detail, path) {
            // Already shown on the file itself
            if (kind === "error" && app.page === "setup" && [app.setup.earlier, app.setup.later].some(f => f.error && f.error.title === title)) return
            toast.kind = kind; toast.head = title; toast.body = detail; toast.path = path || ""; toast.on = true; tt.restart() } }
    }

    component Dlg: Popup {
        id: dg
        modal: true; anchors.centerIn: Overlay.overlay; padding: 20; width: 400; focus: true
        background: Panel {}
        Overlay.modal: Rectangle { color: "#660c181f" }
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.dur(140) } }
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.dur(90) } }
    }
    Popup {
        id: look
        width: 270; padding: 16; background: Panel {}
        ColumnLayout { width: parent.width; spacing: 6
            T { text: "Theme"; size: Theme.small; color: Theme.ink2 }
            Seg { name: "Theme"; value: app.settings.theme || "system"; model: [{ value: "system", label: "System" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]; onPicked: v => app.setSetting("theme", v) }
            T { text: "Motion"; size: Theme.small; color: Theme.ink2; Layout.topMargin: 10 }
            Seg { name: "Motion"; value: app.settings.motion || "system"; model: [{ value: "system", label: "System" }, { value: "reduced", label: "Reduced" }, { value: "full", label: "Full" }]; onPicked: v => app.setSetting("motion", v) }
            T { text: "Metricroot " + app.version + " (Alpha 1)"; size: Theme.small; color: Theme.ink3; Layout.topMargin: 12 } }
    }
    Dlg {
        id: ren
        property string cid
        onOpened: { renF.forceActiveFocus(); renF.selectAll() }
        function ok() { if (renF.text.trim()) { app.renameComparison(cid, renF.text.trim()); close() } }
        ColumnLayout { width: parent.width; spacing: 12
            T { text: "Rename comparison"; strong: true; size: Theme.head }
            Field { id: renF; Layout.fillWidth: true; name: "Name"; onAccepted: ren.ok() }
            RowLayout { Layout.alignment: Qt.AlignRight; spacing: 8; Btn { text: "Cancel"; onClicked: ren.close() } Btn { kind: "primary"; text: "Rename"; onClicked: ren.ok() } } }
    }
    Dlg {
        id: del
        property string cid
        property string cname
        onOpened: delCancel.forceActiveFocus()
        ColumnLayout { width: parent.width; spacing: 10
            T { text: "Delete “" + del.cname + "”?"; strong: true; size: Theme.head; Layout.fillWidth: true; wrapMode: Text.Wrap }
            T { text: "This removes its runs and the stored copies of its files. Your original files are not touched. It can’t be undone."; color: Theme.ink2; wrapMode: Text.Wrap; Layout.fillWidth: true }
            RowLayout { Layout.alignment: Qt.AlignRight; Layout.topMargin: 6; spacing: 8
                Btn { id: delCancel; text: "Cancel"; onClicked: del.close() }
                Btn { text: "Delete comparison"; onClicked: { app.deleteComparison(del.cid); del.close() } } } }
    }
}
