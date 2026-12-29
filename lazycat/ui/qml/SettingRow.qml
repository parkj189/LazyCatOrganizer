import QtQuick
import QtQuick.Layouts

// A setting: what it is on the left, the control for it on the right.
Rectangle {
    id: setting
    property string title
    property string about: ""
    default property alias control: slot.data

    Layout.fillWidth: true
    implicitHeight: Math.max(58, words.implicitHeight + 20)
    radius: Theme.radius
    color: Theme.card
    border.color: Theme.line

    RowLayout {
        anchors { fill: parent; leftMargin: 16; rightMargin: 14 }
        spacing: 12
        ColumnLayout {
            id: words
            Layout.fillWidth: true
            spacing: 2
            Label {
                Layout.fillWidth: true
                text: setting.title
                color: Theme.text
                font.pixelSize: 14
                elide: Text.ElideMiddle
            }
            Label {
                Layout.fillWidth: true
                visible: text !== ""
                text: setting.about
                wrapMode: Text.Wrap
            }
        }
        RowLayout {
            id: slot
            spacing: 6
        }
    }
}
