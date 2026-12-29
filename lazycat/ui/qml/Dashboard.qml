import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import QtQuick.Window
import LazyCat

// The big window: history, duplicates and settings.
Window {
    id: dashboard
    property string page: "activity"

    width: 900
    height: 640
    minimumWidth: 680
    minimumHeight: 460
    title: "LazyCatOrganizer"
    color: Theme.window

    Column {
        id: nav
        width: 196
        padding: 10
        topPadding: 14
        spacing: 4
        Repeater {
            model: [{ page: "activity", text: "Activity", glyph: "\uE81C" },
                    { page: "duplicates", text: "Duplicates", glyph: "\uE8C8" },
                    { page: "settings", text: "Settings", glyph: "\uE713" }]
            T.TabButton {
                id: tab
                required property var modelData
                readonly property bool current: dashboard.page === modelData.page
                width: nav.width - 20
                height: 38
                hoverEnabled: true
                text: modelData.text
                onClicked: dashboard.page = modelData.page
                Keys.onReturnPressed: click()
                contentItem: Row {
                    leftPadding: 14
                    spacing: 12
                    Text {
                        text: tab.modelData.glyph
                        font.family: Theme.icons
                        font.pixelSize: 16
                        color: Theme.text
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        text: tab.text
                        font.pixelSize: 14
                        font.weight: tab.current ? Font.DemiBold : Font.Normal
                        color: Theme.text
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                background: Rectangle {
                    radius: Theme.radius
                    color: tab.current || tab.hovered ? Theme.hover : "transparent"
                    Rectangle {
                        visible: tab.current
                        width: 3; height: 18; radius: 1.5
                        color: Theme.accent
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    FocusRing { visible: tab.visualFocus }
                }
            }
        }
    }

    Rectangle {
        anchors { left: nav.right; right: parent.right; top: parent.top; bottom: parent.bottom }
        color: Theme.card
        radius: 8
        // Only the corner next to the navigation is meant to be round.
        anchors.rightMargin: -8
        anchors.bottomMargin: -8
        border.color: Theme.line

        Loader {
            anchors { fill: parent; rightMargin: 8; bottomMargin: 8 }
            source: ({ activity: "ActivityPage.qml", duplicates: "DuplicatesPage.qml",
                       settings: "SettingsPage.qml" })[dashboard.page]
        }
    }
}
