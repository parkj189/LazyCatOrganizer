import QtQuick
import QtQuick.Templates as T

// A row of options of which exactly one is chosen.
Rectangle {
    id: bar
    property var options: []  // [{value, text}]
    property string value
    signal chosen(string value)

    implicitHeight: 32
    implicitWidth: options.length * 100
    radius: Theme.radius + 1
    color: Theme.plainFill
    border.color: Theme.line

    Row {
        anchors.fill: parent
        anchors.margins: 2
        Repeater {
            model: bar.options
            T.RadioButton {
                id: option
                required property var modelData
                width: parent.width / bar.options.length
                height: parent.height
                hoverEnabled: true
                checked: bar.value === modelData.value
                text: modelData.text
                Accessible.name: text
                onClicked: bar.chosen(modelData.value)
                contentItem: Text {
                    textFormat: Text.PlainText
                    text: option.text
                    font.pixelSize: 13
                    font.weight: option.checked ? Font.DemiBold : Font.Normal
                    color: option.checked ? Theme.text : Theme.faint
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                background: Rectangle {
                    radius: Theme.radius - 1
                    color: option.checked ? Theme.card : option.hovered ? Theme.hover : "transparent"
                    border.width: option.checked ? 1 : 0
                    border.color: Theme.line
                    Rectangle {
                        visible: option.checked
                        width: 18; height: 3; radius: 1.5
                        color: Theme.accent
                        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter }
                    }
                    FocusRing { visible: option.visualFocus }
                }
            }
        }
    }
}
