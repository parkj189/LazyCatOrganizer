import QtQuick

// Shows where the keyboard is. Only visible when the keyboard is being used.
Rectangle {
    anchors.fill: parent
    anchors.margins: -3
    radius: Theme.radius + 3
    color: "transparent"
    border.width: 2
    border.color: Theme.text
}
