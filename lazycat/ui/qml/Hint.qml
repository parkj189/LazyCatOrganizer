import QtQuick
import QtQuick.Templates as T

// A tooltip. Put it inside the thing it describes.
T.ToolTip {
    id: hint
    delay: 500
    margins: 6
    y: parent ? parent.height + 6 : 0
    x: parent ? (parent.width - width) / 2 : 0
    padding: 8
    topPadding: 5
    bottomPadding: 6
    implicitWidth: Math.min(300, words.implicitWidth + 16)
    implicitHeight: contentItem.implicitHeight + topPadding + bottomPadding
    contentItem: Text {
        id: words
        textFormat: Text.PlainText
        text: hint.text
        color: Theme.text
        font.pixelSize: 12
        wrapMode: Text.Wrap
    }
    background: Rectangle {
        color: Theme.popup
        radius: Theme.radius
        border.color: Theme.line
    }
}
