import QtQuick
import QtQuick.Templates as T

T.Switch {
    id: toggle
    implicitWidth: 44
    implicitHeight: 28
    hoverEnabled: true
    indicator: Rectangle {
        anchors.centerIn: parent
        width: 40; height: 20; radius: 10
        color: toggle.checked ? Theme.accent : Theme.field
        border.width: toggle.checked ? 0 : 1
        border.color: Theme.strongLine
        Rectangle {
            width: toggle.hovered ? 14 : 12
            height: width
            radius: width / 2
            anchors.verticalCenter: parent.verticalCenter
            x: toggle.checked ? parent.width - width - 4 : 4
            color: toggle.checked ? Theme.accentInk : Theme.strongLine
            Behavior on x { NumberAnimation { duration: 90 } }
        }
        FocusRing { visible: toggle.visualFocus; radius: 13 }
    }
}
