import QtQuick
import QtQuick.Templates as T

T.CheckBox {
    id: box
    implicitWidth: 28
    implicitHeight: 28
    hoverEnabled: true
    opacity: enabled ? 1 : 0.4
    indicator: Rectangle {
        anchors.centerIn: parent
        width: 18; height: 18; radius: 4
        color: box.checked ? Theme.accent : box.hovered ? Theme.hover : Theme.field
        border.width: box.checked ? 0 : 1
        border.color: Theme.strongLine
        Text {
            textFormat: Text.PlainText
            anchors.centerIn: parent
            visible: box.checked
            text: "\uE73E"
            font.family: Theme.icons
            font.pixelSize: 12
            color: Theme.accentInk
        }
        FocusRing { visible: box.visualFocus }
    }
}
