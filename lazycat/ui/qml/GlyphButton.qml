import QtQuick
import QtQuick.Templates as T

// A small button that is only an icon. `text` is its name, shown as a hint.
T.Button {
    id: button
    property string glyph
    property color ink: Theme.faint
    property color fillHover: Theme.hover
    property int size: 14

    implicitWidth: 30
    implicitHeight: 28
    hoverEnabled: true
    Accessible.name: text
    Keys.onReturnPressed: click()

    contentItem: Text {
        textFormat: Text.PlainText
        text: button.glyph
        font.family: Theme.icons
        font.pixelSize: button.size
        color: button.ink
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    background: Rectangle {
        radius: Theme.radius
        color: button.hovered || button.down ? button.fillHover : "transparent"
        FocusRing { visible: button.visualFocus }
    }
    Hint {
        text: button.text
        visible: button.hovered && button.glyph !== ""
    }
}
