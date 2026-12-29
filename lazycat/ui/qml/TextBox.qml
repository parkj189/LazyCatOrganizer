import QtQuick
import QtQuick.Templates as T

T.TextField {
    id: box
    property string label: ""  // for screen readers
    property string problem: ""
    property string glyph: ""
    readonly property string purpose: label || placeholderText
    // The area this box scrolls in, if it does. Once a box is completely out of
    // sight, Qt's software renderer forgets to cut off its text, which then
    // shows up on top of something else.
    property Flickable view: null
    readonly property bool inView: {
        if (!view)
            return true
        void view.contentHeight, y, parent?.y  // look again when things move
        const top = mapToItem(view.contentItem, 0, 0).y - view.contentY
        return top + height > 0 && top < view.height
    }
    opacity: inView ? 1 : 0

    implicitHeight: 32
    implicitWidth: 120
    leftPadding: glyph ? 32 : 10
    rightPadding: 10
    font: Qt.application.font  // controls would take the older Segoe UI
    color: Theme.text
    selectionColor: Theme.accent
    selectedTextColor: Theme.accentInk
    placeholderTextColor: Theme.faint
    verticalAlignment: TextInput.AlignVCenter
    selectByMouse: true
    Accessible.name: purpose
    // Qt keeps the name of a password box to itself, but not its description.
    Accessible.description: problem || (echoMode === TextInput.Password ? purpose : "")
    clip: true

    Text {
        textFormat: Text.PlainText
        visible: !box.length && !box.preeditText
        text: box.placeholderText
        font: box.font
        color: Theme.faint
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
        anchors { fill: parent; leftMargin: box.leftPadding; rightMargin: box.rightPadding }
    }
    Text {
        textFormat: Text.PlainText
        visible: box.glyph !== ""
        text: box.glyph
        font.family: Theme.icons
        font.pixelSize: 13
        color: Theme.faint
        x: 11
        anchors.verticalCenter: parent.verticalCenter
    }
    background: Rectangle {
        radius: Theme.radius
        color: Theme.field
        border.color: box.problem ? Theme.bad : Theme.line
        Rectangle {
            // The line under a text box, as elsewhere in Windows 11.
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 2; rightMargin: 2 }
            height: box.activeFocus ? 2 : 1
            color: box.problem ? Theme.bad : box.activeFocus ? Theme.accent : Theme.strongLine
        }
    }
}
