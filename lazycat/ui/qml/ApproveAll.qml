import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import LazyCat

// Everything "approve all" is about to do, to look over first.
ColumnLayout {
    id: all
    property var files: []  // as they were when the list was opened; only these get approved
    property int remaining: 0
    signal closed()

    visible: false
    spacing: 2

    function open() {
        const plan = App.plan()
        files = plan.files
        remaining = plan.remaining
        visible = true
    }
    function close() {
        visible = false
        closed()
    }

    Label {
        Layout.fillWidth: true
        text: `Approve all ${all.files.length} as suggested?`
        color: Theme.text
        font.pixelSize: 15
        font.weight: Font.DemiBold
    }
    Label {
        visible: all.remaining > 0
        Layout.fillWidth: true
        text: all.remaining === 1 ? "One file without a clear suggestion stays here."
                             : `${all.remaining} files without a clear suggestion stay here.`
    }
    ListView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.topMargin: 8
        Layout.bottomMargin: 8
        clip: true
        model: all.files
        boundsBehavior: Flickable.StopAtBounds
        T.ScrollBar.vertical: Scroller {}
        delegate: RowLayout {
            id: line
            required property var modelData
            width: ListView.view.width - 10
            height: 42
            spacing: 9
            FileIcon { kind: line.modelData.kind; size: 1.2 }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Label {
                    Layout.fillWidth: true
                    text: line.modelData.name
                    color: Theme.text
                    font.pixelSize: 13
                    elide: Text.ElideMiddle
                }
                Label {
                    Layout.fillWidth: true
                    text: line.modelData.where
                    elide: Text.ElideMiddle
                }
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        PushButton {
            Layout.preferredWidth: 96
            text: "Back"
            onClicked: all.close()
        }
        PushButton {
            Layout.fillWidth: true
            primary: true
            text: `Approve all ${all.files.length}`
            onClicked: {
                App.approveAll(all.files.map(file => file.id))
                all.close()
            }
        }
    }
}
