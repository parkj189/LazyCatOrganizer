import QtQuick
import QtQuick.Templates as T

T.Button {
    id: button
    property bool primary: false
    property string glyph: ""
    property string hint: ""

    implicitHeight: 34
    implicitWidth: Math.max(76, label.implicitWidth + 28)
    hoverEnabled: true
    Accessible.name: text
    opacity: enabled ? 1 : 0.5
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()

    contentItem: Item {
        Row {
            id: label
            anchors.centerIn: parent
            spacing: 8
            Text {
                textFormat: Text.PlainText
                visible: button.glyph !== ""
                text: button.glyph
                font.family: Theme.icons
                font.pixelSize: 14
                color: words.color
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                id: words
                textFormat: Text.PlainText
                text: button.text
                font.pixelSize: 14
                font.weight: button.primary ? Font.DemiBold : Font.Normal
                color: button.primary ? Theme.accentInk : Theme.text
            }
        }
    }
    background: Rectangle {
        radius: Theme.radius
        color: button.primary
            ? (button.down ? Theme.accentDown : button.hovered ? Theme.accentHover : Theme.accent)
            : Theme.field
        border.width: button.primary ? 0 : 1
        border.color: Theme.line
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            visible: !button.primary && (button.hovered || button.down)
            color: button.down ? Theme.down : Theme.hover
        }
        FocusRing { visible: button.visualFocus }
    }
    Hint {
        text: button.hint
        visible: button.hovered && text !== ""
    }
}
