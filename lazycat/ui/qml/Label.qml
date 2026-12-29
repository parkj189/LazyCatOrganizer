import QtQuick

// Words that stand on their own. Screen readers find these, but not a plain Text.
Text {
    color: Theme.faint
    font.pixelSize: 12
    Accessible.role: Accessible.StaticText
    Accessible.name: text
}
