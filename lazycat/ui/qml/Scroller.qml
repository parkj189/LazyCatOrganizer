import QtQuick
import QtQuick.Templates as T

// A slim scroll bar that only shows up when there is something to scroll.
T.ScrollBar {
    id: bar
    implicitWidth: 10
    padding: 2
    visible: size < 1
    minimumSize: 0.08
    contentItem: Rectangle {
        implicitWidth: 6
        radius: 3
        color: Theme.strongLine
        opacity: bar.pressed ? 0.9 : bar.hovered ? 0.7 : 0.35
    }
}
