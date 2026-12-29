pragma Singleton
import QtQuick
import LazyCat

// The neutral surfaces of Windows 11, with the cat's orange as the only accent.
QtObject {
    readonly property bool dark: App.dark

    readonly property color accent: "#fda738"
    readonly property color accentHover: dark ? "#ffb858" : "#f59b28"
    readonly property color accentDown: dark ? "#dd9233" : "#e38d20"
    readonly property color accentInk: "#2b1206"
    readonly property color link: dark ? "#ffbd66" : "#8a4a00"

    readonly property color window: dark ? "#202020" : "#f3f3f3"
    readonly property color card: dark ? "#2b2b2b" : "#ffffff"
    readonly property color field: dark ? "#353535" : "#fbfbfb"
    readonly property color popup: dark ? "#303030" : "#ffffff"
    readonly property color line: dark ? "#404040" : "#e0e0e0"
    readonly property color strongLine: dark ? "#9a9a9a" : "#868686"
    readonly property color hover: dark ? "#12ffffff" : "#0b000000"
    readonly property color down: dark ? "#1cffffff" : "#16000000"

    readonly property color text: dark ? "#f4f4f4" : "#1c1c1c"
    readonly property color faint: dark ? "#b3b3b3" : "#5e5e5e"
    readonly property color bad: dark ? "#ff9ea6" : "#b3101f"
    readonly property color good: dark ? "#8fd694" : "#0e700e"

    readonly property color plainFill: dark ? "#353535" : "#f6f6f6"
    readonly property color warnFill: dark ? "#463a1d" : "#fff3d1"
    readonly property color badFill: dark ? "#4a2a2b" : "#fde8ea"

    readonly property int radius: 5
    readonly property string icons: App.iconFont
}
