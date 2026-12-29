import QtQuick
import QtQuick.Templates as T
import LazyCat

// Shows the chosen folder. Clicking it opens a searchable list of all of them.
T.Button {
    id: box
    property string label: ""  // for screen readers
    property string folder
    property string problem: ""
    signal picked(string path)
    function close() { list.close() }

    implicitHeight: 32
    implicitWidth: 120
    hoverEnabled: true
    text: folder ? App.folderLabel(folder) : "Pick a folder"
    Accessible.name: `${label}: ${text}`
    onClicked: list.open()
    onVisibleChanged: if (!visible) close()  // the list floats above everything and wouldn't go by itself
    Keys.onReturnPressed: click()
    Keys.onDownPressed: list.open()

    contentItem: Item {
        Text {
            id: words
            textFormat: Text.PlainText
            text: box.text
            font.pixelSize: 14
            color: Theme.text
            elide: Text.ElideLeft
            verticalAlignment: Text.AlignVCenter
            anchors { fill: parent; leftMargin: 10; rightMargin: 28 }
        }
        Text {
            textFormat: Text.PlainText
            text: "\uE70D"
            font.family: Theme.icons
            font.pixelSize: 11
            color: Theme.faint
            anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
        }
    }
    background: Rectangle {
        radius: Theme.radius
        color: Theme.field
        border.color: box.problem ? Theme.bad : Theme.line
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            color: box.hovered ? Theme.hover : "transparent"
        }
        FocusRing { visible: box.visualFocus }
    }
    Hint {
        text: box.folder
        visible: box.hovered && !list.visible && text !== ""
    }

    T.Popup {
        id: list
        margins: 10
        y: -4
        width: Math.max(box.width, 300)
        padding: 6
        focus: true
        // Set once, so that the list doesn't jump around while searching.
        onAboutToShow: {
            search.text = ""
            height = Math.min(300, 54 + Math.max(2, App.matchFolders("").length) * 44)
        }
        onOpened: {
            search.forceActiveFocus()
            rows.choose(box.folder)
            App.refreshFolders()
        }
        background: Rectangle {
            color: Theme.popup
            radius: Theme.radius + 3
            border.color: Theme.line
        }
        contentItem: Item {
            function pick(index) {
                const match = rows.matches[index]
                if (match) {
                    list.close()
                    box.picked(match.path)
                }
            }
            TextBox {
                id: search
                width: parent.width
                glyph: "\uE721"
                label: "Search your folders"
                placeholderText: "Search your folders"
                Keys.onDownPressed: rows.incrementCurrentIndex()
                Keys.onUpPressed: rows.decrementCurrentIndex()
                onTextEdited: rows.choose("")
                Keys.onReturnPressed: parent.pick(rows.currentIndex)
                Keys.onEnterPressed: parent.pick(rows.currentIndex)
            }
            Label {
                visible: rows.count === 0
                text: "No folder matches."
                font.pixelSize: 13
                anchors { horizontalCenter: parent.horizontalCenter; top: search.bottom; topMargin: 14 }
            }
            ListView {
                id: rows
                anchors { top: search.bottom; topMargin: 6; left: parent.left; right: parent.right; bottom: parent.bottom }
                clip: true
                property var matches: {
                    void App.folderRevision
                    return list.visible ? App.matchFolders(search.text) : []
                }
                property string aim  // the folder that Enter would pick
                onCurrentIndexChanged: aim = matches[currentIndex]?.path ?? ""
                onMatchesChanged: {
                    const before = aim
                    model = matches
                    choose(before)
                }
                function choose(path) {  // or the first one, which is the best match
                    currentIndex = Math.max(0, matches.findIndex(match => match.path === path))
                    aim = matches[currentIndex]?.path ?? ""
                    positionViewAtIndex(currentIndex, ListView.Contain)
                }
                boundsBehavior: Flickable.StopAtBounds
                T.ScrollBar.vertical: Scroller {}
                delegate: T.ItemDelegate {
                    id: row
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    height: 44
                    hoverEnabled: true
                    onClicked: list.contentItem.pick(index)
                    Accessible.name: modelData.label
                    contentItem: Column {
                        leftPadding: 10
                        topPadding: 4
                        Text {
                            textFormat: Text.PlainText
                            width: row.width - 24
                            text: row.modelData.label
                            font.pixelSize: 14
                            color: Theme.text
                            elide: Text.ElideMiddle
                        }
                        Label {
                            width: row.width - 24
                            text: row.modelData.root ? "Library folder" : row.modelData.parent
                            elide: Text.ElideLeft
                        }
                    }
                    background: Rectangle {
                        radius: Theme.radius
                        color: row.hovered || row.index === rows.currentIndex ? Theme.hover : "transparent"
                        Rectangle {
                            visible: row.modelData.path === box.folder
                            width: 3; height: 18; radius: 1.5
                            color: Theme.accent
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                    Hint {
                        text: row.modelData.path
                        visible: row.hovered
                    }
                }
            }
        }
    }
}
