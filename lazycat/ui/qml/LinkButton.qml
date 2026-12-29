import QtQuick
import QtQuick.Templates as T

// A quiet button that is only text.
T.Button {
    id: button
    property int size: 13

    implicitHeight: 26
    implicitWidth: words.implicitWidth + 12
    hoverEnabled: true
    Accessible.name: text
    opacity: enabled ? 1 : 0.5
    Keys.onReturnPressed: click()

    contentItem: Text {
        id: words
        textFormat: Text.PlainText
        text: button.text
        font.pixelSize: button.size
        font.weight: Font.DemiBold
        color: Theme.link
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: Theme.radius
        color: button.down ? Theme.down : button.hovered ? Theme.hover : "transparent"
        FocusRing { visible: button.visualFocus }
    }
}
