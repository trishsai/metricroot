import QtQuick
// Text. Plain text only, because most strings come from somebody's file.
Text {
    property int size: Theme.body
    property bool figure: false
    property bool strong: false
    color: Theme.ink
    textFormat: Text.PlainText
    font.family: figure ? Theme.figure : Theme.text
    font.pixelSize: size
    font.weight: strong ? Font.DemiBold : figure ? Font.Medium : Font.Normal
    font.features: { "tnum": 1, "lnum": 1 }
    font.letterSpacing: size >= 30 ? -0.6 : size >= 20 ? -0.2 : 0
    renderType: Text.NativeRendering
    elide: wrapMode === Text.NoWrap ? Text.ElideRight : Text.ElideNone
    lineHeight: wrapMode === Text.NoWrap ? 1.0 : 1.25
    verticalAlignment: Text.AlignVCenter
}
