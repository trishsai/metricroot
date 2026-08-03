pragma Singleton
import QtQuick

// Role-named design tokens. Components use these names and never raw values.
QtObject {
    id: t
    property string mode: "system"      // system | light | dark
    property bool reduceMotion: false
    readonly property bool dark: mode === "dark" || (mode === "system" && Application.styleHints.colorScheme === Qt.ColorScheme.Dark)

    // Surfaces
    readonly property color side: dark ? "#0b161d" : "#e9f0f3"
    readonly property color page: dark ? "#101d25" : "#f6f9fa"
    readonly property color ground: dark ? "#15242d" : "#ffffff"
    readonly property color raised: dark ? "#1b2d38" : "#ffffff"
    readonly property color sunken: dark ? "#0c181f" : "#eaf0f3"
    readonly property color line: dark ? "#263a45" : "#d9e3e8"
    readonly property color lineStrong: dark ? "#5d7480" : "#8297a2"
    readonly property color hover: dark ? "#12ffffff" : "#0d10242f"
    readonly property color pressed: dark ? "#1fffffff" : "#1a10242f"
    readonly property color selected: dark ? "#21384a" : "#dfeaf6"

    // Ink
    readonly property color ink: dark ? "#e8eff2" : "#10242f"
    readonly property color ink2: dark ? "#aabbc4" : "#435966"
    readonly property color ink3: dark ? "#8b9fa9" : "#5b707c"
    readonly property color action: dark ? "#e8eff2" : "#14303e"
    readonly property color actionInk: dark ? "#10242f" : "#ffffff"
    readonly property color focus: dark ? "#6db1ff" : "#1f74d6"

    // Record classes. Validated for colour-blind separation on both surfaces.
    readonly property color cNew: dark ? "#3aa38f" : "#1c917d"
    readonly property color cRemoved: dark ? "#22709f" : "#00578a"
    readonly property color cChanged: dark ? "#4699fe" : "#4295fa"
    readonly property color cMoved: dark ? "#b04280" : "#d36ebf"
    readonly property color cUncertain: dark ? "#c78b28" : "#b97515"
    readonly property color cFilter: dark ? "#7f939d" : "#6b7f8a"

    // Status
    readonly property color okInk: dark ? "#8ad5c6" : "#14665a"
    readonly property color warnInk: dark ? "#ecc88d" : "#74470a"
    readonly property color warnFill: dark ? "#2a2519" : "#fbf4e6"
    readonly property color warnLine: dark ? "#4d4026" : "#ecd9b6"
    readonly property color critInk: dark ? "#f3b1ab" : "#8c2f2a"
    readonly property color critFill: dark ? "#301f20" : "#fbeeec"
    readonly property color critLine: dark ? "#573233" : "#efccc8"
    readonly property color critMark: dark ? "#e0736a" : "#b5443c"

    readonly property string text: "Archivo"
    readonly property string figure: "Archivo Expanded"
    readonly property int micro: 11
    readonly property int small: 12
    readonly property int body: 13
    readonly property int head: 15
    readonly property int title: 21
    readonly property int hero: 34

    readonly property int rControl: 7
    readonly property int rPanel: 12
    readonly property int control: 30

    function dur(ms) { return reduceMotion ? 0 : ms }
    function classColor(k) {
        switch (k) {
        case "new": return cNew
        case "removed": return cRemoved
        case "changed": return cChanged
        case "moved": case "moved_in": case "moved_out": return cMoved
        case "uncertain": case "unexplained": return cUncertain
        case "entered_filter": case "left_filter": return cFilter
        }
        return ink2
    }
    function sevInk(s) { return s === "critical" ? critInk : s === "caution" ? warnInk : ink2 }
    function sevMark(s) { return s === "critical" ? critMark : s === "caution" ? cUncertain : ink3 }
}
