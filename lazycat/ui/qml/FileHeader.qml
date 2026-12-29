import QtQuick
import QtQuick.Layouts
import LazyCat

// Which file the card is about.
RowLayout {
    id: header
    property alias extra: slot.data
    spacing: 12

    FileIcon { kind: App.card.kind ?? "other" }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 1
        Label {
            id: title
            Layout.fillWidth: true
            text: App.card.name ?? ""
            color: Theme.text
            font.pixelSize: 15
            font.weight: Font.DemiBold
            elide: Text.ElideMiddle
            HoverHandler { id: over }
            Hint {
                text: title.text
                visible: over.hovered && title.truncated
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 18
            spacing: 4
            Label {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: (App.card.about ?? "") + (App.waiting ? ` · ${App.waiting} more` : "")
            }
            RowLayout { id: slot }
        }
    }
}
