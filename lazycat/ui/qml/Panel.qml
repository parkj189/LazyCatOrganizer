import QtQuick
import QtQuick.Window
import LazyCat

// The small window that stays on top: the cat's room above, one card below.
// It never changes size; only what's on the card does.
Window {
    id: panel
    width: 380
    height: 570
    title: "LazyCatOrganizer"
    color: Theme.window
    // Not a Qt.Tool: those have no button in the taskbar.
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint | Qt.WindowStaysOnTopHint

    signal hideRequested()
    onClosing: event => {
        event.accepted = false  // "Close window" in the taskbar only puts the panel away
        hideRequested()
    }

    Shortcut {
        sequence: "Esc"
        onActivated: if (!review.back()) panel.hideRequested()
    }

    Item {
        id: room
        width: parent.width
        height: 144
        clip: true

        PixelStage {
            id: stage
            cat: App.cat
            dark: App.dark
            still: !App.animated
            running: panel.visible && panel.visibility !== Window.Minimized
            readonly property real ratio: panel.Screen.devicePixelRatio
            function refit() { fit(panel.width, room.height, ratio) }  // the room itself has no width yet at first
            onRatioChanged: refit()
            Component.onCompleted: refit()
        }
        Connections {
            target: App
            function onSceneChanged() { stage.refresh() }
        }

        DragHandler {
            target: null
            onActiveChanged: if (active) panel.startSystemMove()
        }
        TapHandler {
            onTapped: event => stage.pet(event.position.x - stage.x, event.position.y - stage.y)
        }

        // The status line and the window's buttons, on the front edge of the stage.
        Row {
            id: controls
            anchors { right: parent.right; bottom: parent.bottom; rightMargin: 4 }
            height: stage.apron
            component Control: GlyphButton {
                implicitWidth: 28
                implicitHeight: controls.height
                ink: "#fbeed8"
                fillHover: "#33ffffff"
                size: 12
            }
            Control {
                visible: App.canUndo
                implicitWidth: 52
                text: "Undo"
                onClicked: App.undoLast()
                contentItem: Text {
                    textFormat: Text.PlainText
                    text: "Undo"
                    color: "#ffd18a"
                    font.pixelSize: 13
                    font.weight: Font.Bold
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
            Control {
                glyph: App.paused ? "\uE768" : "\uE769"
                text: App.paused ? "Resume watching" : "Pause watching"
                onClicked: App.togglePause()
            }
            Control {
                glyph: "\uE713"
                text: "Settings"
                onClicked: App.openDashboard("settings")
            }
            Control {
                glyph: "\uE921"
                text: "Minimize"
                onClicked: panel.showMinimized()
            }
        }
        Label {
            id: words
            anchors { left: parent.left; leftMargin: 14; right: controls.left; rightMargin: 8; bottom: parent.bottom }
            height: stage.apron
            text: App.status
            color: "#fbeed8"
            font.pixelSize: 13
            font.weight: Font.DemiBold
            elide: App.phase === "thinking" ? Text.ElideMiddle : Text.ElideRight  // file names end in what matters
            verticalAlignment: Text.AlignVCenter
            HoverHandler { id: over }
            Hint {
                text: words.text
                visible: words.truncated && (over.hovered || App.flashing)
            }
        }
    }

    FocusFollower { item: panel.activeFocusItem }

    Rectangle {
        anchors { top: room.bottom; bottom: parent.bottom; left: parent.left; right: parent.right; margins: 12 }
        radius: 8
        color: Theme.card
        border.color: Theme.line

        ReviewCard {
            id: review
            anchors { fill: parent; margins: 14 }
            visible: App.phase === "review"
        }
        HomeCard {
            anchors { fill: parent; margins: 14 }
            visible: App.phase === "idle" || App.phase === "thinking"
        }
        SetupCard {
            anchors { fill: parent; margins: 14 }
            visible: App.phase === "setup"
        }
    }
}
