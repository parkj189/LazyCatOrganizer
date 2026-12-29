import QtQuick

// Words that stand on their own. Screen readers find these, but not a plain Text.
// Like every Text here, it takes no markup: file names and Claude's reasons come from
// outside, and an <img> in them would make Qt fetch something from the internet.
Text {
    textFormat: Text.PlainText
    color: Theme.faint
    font.pixelSize: 12
    Accessible.role: Accessible.StaticText
    Accessible.name: text
}
