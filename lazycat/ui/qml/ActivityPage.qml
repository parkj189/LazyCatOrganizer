import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import QtQuick.Window
import LazyCat

Item {
    id: activity
    // No work for a page nobody sees
    readonly property var entries: visible && Window.visibility !== Window.Hidden ? App.history : null
    onEntriesChanged: {
        if (!entries)
            return
        const place = rows.contentY - rows.originY  // a new list would start at the top
        rows.model = entries
        rows.forceLayout()
        rows.contentY = rows.originY + Math.max(0, Math.min(place, rows.contentHeight - rows.height))
    }

    PageTitle {
        id: title
        text: "Activity"
        x: 24
        y: 18
    }
    Label {
        visible: rows.count === 0
        anchors.centerIn: parent
        text: "Nothing has been filed yet."
        font.pixelSize: 14
    }
    ListView {
        id: rows
        anchors { top: title.bottom; topMargin: 12; left: parent.left; right: parent.right; bottom: parent.bottom }
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        T.ScrollBar.vertical: Scroller {}
        delegate: Rectangle {
            id: row
            required property var modelData
            required property int index
            readonly property bool failed: modelData.action === "failed"
            width: ListView.view.width
            height: 62
            color: over.hovered ? Theme.hover : "transparent"
            HoverHandler { id: over }
            Rectangle {
                visible: row.index > 0
                anchors { left: parent.left; right: parent.right; leftMargin: 24; rightMargin: 24 }
                height: 1
                color: Theme.line
            }
            RowLayout {
                anchors { fill: parent; leftMargin: 24; rightMargin: 24 }
                spacing: 14
                opacity: row.modelData.undone ? 0.55 : 1
                FileIcon { kind: row.modelData.kind; size: 1.6 }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    RowLayout {
                        spacing: 8
                        Label {
                            Layout.fillWidth: true
                            Layout.maximumWidth: Math.ceil(implicitWidth)  // a layout rounds down, and then "…" appears
                            text: row.modelData.name
                            color: Theme.text
                            font.pixelSize: 14
                            font.weight: Font.DemiBold
                            elide: Text.ElideMiddle
                        }
                        Label {
                            // What the name leaves, but never less than this
                            Layout.fillWidth: true
                            Layout.minimumWidth: Math.min(implicitWidth, row.width * 0.12)
                            Layout.preferredWidth: Layout.minimumWidth
                            text: row.modelData.undone ? "Undone" : row.modelData.where
                            color: row.failed ? Theme.bad : Theme.faint
                            font.pixelSize: 13
                            elide: Text.ElideRight
                        }
                    }
                    Label {
                        id: note
                        Layout.fillWidth: true
                        text: row.modelData.problem ? `Couldn't undo. ${row.modelData.problem}`
                            : (row.modelData.oldName ? `Was ${row.modelData.oldName}. ` : "") + row.modelData.reason
                        color: row.modelData.problem ? Theme.bad : Theme.faint
                        elide: Text.ElideRight
                        HoverHandler { id: overNote }
                        Hint {
                            text: note.text
                            visible: overNote.hovered && note.truncated
                        }
                    }
                }
                GlyphButton {
                    opacity: over.hovered || activeFocus ? 1 : 0
                    glyph: "\uE838"
                    text: "Show in folder"
                    onClicked: App.reveal(row.modelData.path)
                }
                Label {
                    Layout.preferredWidth: 96
                    horizontalAlignment: Text.AlignRight
                    text: row.modelData.when
                }
                Item {
                    Layout.preferredWidth: 64
                    Layout.preferredHeight: 28
                    PushButton {
                        anchors.fill: parent
                        visible: row.modelData.undoable
                        text: "Undo"
                        onClicked: App.undo(row.modelData.id)
                    }
                }
            }
        }
    }
}
