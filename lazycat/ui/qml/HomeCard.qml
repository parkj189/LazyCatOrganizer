import QtQuick
import QtQuick.Layouts
import LazyCat

// What's on the card while there is nothing to decide.
Item {
    id: home
    readonly property bool thinking: App.phase === "thinking"
    readonly property bool showing: !thinking

    // After an undo the next file moves up, right under a second click.
    Timer { id: pause; interval: 600 }

    ColumnLayout {
        anchors { top: parent.top; left: parent.left; right: parent.right; bottom: links.top; bottomMargin: 6 }
        spacing: 8

        FileHeader {
            visible: home.thinking
            Layout.fillWidth: true
        }
        Rectangle {
            id: track
            visible: home.thinking
            Layout.fillWidth: true
            height: 3
            radius: 1.5
            color: Theme.line
            clip: true
            Rectangle {
                width: parent.width * 0.3
                height: parent.height
                radius: 1.5
                color: Theme.accent
                x: track.width * 0.35
                NumberAnimation on x {
                    running: track.visible && App.animated
                    from: -track.width * 0.3
                    to: track.width
                    duration: 1300
                    loops: Animation.Infinite
                    easing.type: Easing.InOutQuad
                }
            }
        }
        // Holds the place of the suggestion that's on its way
        Repeater {
            model: home.thinking ? [[328, 50], [328, 32], [48, 10], [328, 32], [60, 10], [328, 32]] : []
            Rectangle {
                required property var modelData
                Layout.preferredWidth: modelData[0]
                Layout.maximumWidth: home.width
                Layout.preferredHeight: modelData[1]
                radius: Theme.radius
                color: Theme.plainFill
            }
        }
        Item { visible: home.thinking; Layout.fillHeight: true }

        Banner {
            visible: !home.thinking && App.claude.needsSettings
            Layout.fillWidth: true
            tone: "warn"
            title: App.claude.text
            text: "Until that's fixed you'll get guesses instead of suggestions."
            link: "Settings"
            onLinkClicked: App.openDashboard("settings")
        }
        Banner {
            visible: !home.thinking && App.missing.length > 0
            Layout.fillWidth: true
            tone: "warn"
            title: App.missing.length === 1 ? "A folder to sort into isn't there"
                                            : `${App.missing.length} folders to sort into aren't there`
            paths: App.missing
            text: !App.stranded ? "" : App.missing.length === 1 ? "New files wait until it's back."
                                                                : "New files wait until one of them is back."
            link: "Settings"
            onLinkClicked: App.openDashboard("settings")
        }
        Banner {
            visible: !home.thinking && !App.reachable
            Layout.fillWidth: true
            tone: "warn"
            title: "The folder to watch isn't there"
            paths: [App.options.watchFolder]
            link: "Settings"
            onLinkClicked: App.openDashboard("settings")
        }

        Label {
            visible: home.showing && App.recent.length > 0
            text: "Recently filed"
            color: Theme.text
            font.pixelSize: 14
            font.weight: Font.DemiBold
        }
        ListView {
            visible: home.showing && App.recent.length > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            interactive: contentHeight > height
            boundsBehavior: Flickable.StopAtBounds
            model: App.recent
            spacing: 2
            delegate: Rectangle {
                id: row
                required property var modelData
                width: ListView.view.width
                height: 42
                radius: Theme.radius
                color: over.hovered ? Theme.hover : "transparent"
                HoverHandler { id: over }
                RowLayout {
                    anchors { fill: parent; leftMargin: 4; rightMargin: 2 }
                    spacing: 9
                    FileIcon { kind: row.modelData.kind; size: 1.2 }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Label {
                            Layout.fillWidth: true
                            text: row.modelData.name
                            color: Theme.text
                            font.pixelSize: 13
                            elide: Text.ElideMiddle
                        }
                        Label {
                            Layout.fillWidth: true
                            text: row.modelData.where
                            elide: Text.ElideLeft
                            horizontalAlignment: Text.AlignLeft
                        }
                    }
                    GlyphButton {
                        visible: over.hovered
                        glyph: "\uE838"
                        text: "Show in folder"
                        onClicked: App.reveal(row.modelData.path)
                    }
                    GlyphButton {
                        visible: over.hovered
                        glyph: "\uE7A7"
                        text: "Undo"
                        enabled: !pause.running
                        onClicked: {
                            pause.start()
                            App.undo(row.modelData.id)
                        }
                    }
                    Label {
                        visible: !over.hovered
                        Layout.rightMargin: 6
                        text: row.modelData.when
                    }
                }
            }
        }

        Item { visible: home.showing && App.recent.length === 0; Layout.fillHeight: true }
        Label {
            visible: home.showing && App.recent.length === 0
            Layout.fillWidth: true
            Layout.leftMargin: 20
            Layout.rightMargin: 20
            horizontalAlignment: Text.AlignHCenter
            text: "Nothing filed yet"
            color: Theme.text
            font.pixelSize: 14
            font.weight: Font.DemiBold
        }
        Label {
            visible: home.showing && App.recent.length === 0
            Layout.fillWidth: true
            Layout.leftMargin: 20
            Layout.rightMargin: 20
            horizontalAlignment: Text.AlignHCenter
            text: "Download something, and a suggestion for where to keep it will show up here."
            font.pixelSize: 13
            wrapMode: Text.Wrap
        }
        Item { visible: home.showing && App.recent.length === 0; Layout.fillHeight: true }
    }

    RowLayout {
        id: links
        anchors { bottom: parent.bottom; left: parent.left; right: parent.right; bottomMargin: -4 }
        spacing: 0
        Repeater {
            model: [{ page: "activity", text: "Activity" }, { page: "duplicates", text: "Find duplicates" },
                    { page: "settings", text: "Settings" }]
            LinkButton {
                required property var modelData
                Layout.fillWidth: true
                text: modelData.text
                onClicked: App.openDashboard(modelData.page)
            }
        }
    }
}
