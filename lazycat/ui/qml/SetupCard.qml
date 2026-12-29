import QtQuick
import QtQuick.Layouts
import LazyCat

// Shown until there is at least one folder to sort files into.
ColumnLayout {
    spacing: 8

    Label {
        Layout.fillWidth: true
        text: "Where do you keep your files?"
        color: Theme.text
        font.pixelSize: 17
        font.weight: Font.DemiBold
        wrapMode: Text.Wrap
    }
    Label {
        Layout.fillWidth: true
        text: "Pick a folder, such as Documents. New downloads get a suggestion for where in there they belong. "
            + "Nothing is ever moved without asking you first."
        font.pixelSize: 13
        lineHeight: 1.15
        wrapMode: Text.Wrap
    }
    Item { Layout.fillHeight: true }
    PushButton {
        Layout.fillWidth: true
        primary: true
        text: "Choose a folder"
        onClicked: App.addLibraryFolder(App.pickFolder("Where do you keep your files?", ""))
    }
    LinkButton {
        Layout.fillWidth: true
        text: "All settings"
        onClicked: App.openDashboard("settings")
    }
}
