import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import LazyCat

Item {
    id: duplicates
    readonly property var result: App.duplicates
    readonly property bool scanning: result.state === "scanning"
    property var chosen: ({})  // path -> true for every copy to delete
    property bool confirming: false
    property bool armed: false  // so that a double click doesn't count as the answer, too
    property bool awaiting: false  // the result of a scan, as opposed to the same one with a few copies less

    readonly property var totals: {
        let files = 0, bytes = 0, extra = 0
        for (const group of result.groups) {
            extra += group.files.length - 1
            for (const file of group.files)
                if (chosen[file.path]) {
                    files += 1
                    bytes += group.size
                }
        }
        return { files: files, bytes: bytes, extra: extra }
    }

    // Tick what is surely surplus, or everything but the first of each group,
    // which is the filed or oldest one.
    function select(everything) {
        const picks = {}
        for (const group of result.groups)
            for (const file of group.files.slice(1))
                if (everything || file.surplus)
                    picks[file.path] = true
        chosen = picks
    }
    function count(number) { return number === 1 ? "1 file" : `${number.toLocaleString(Qt.locale(), "f", 0)} files` }
    function summary() {
        if (scanning)
            return result.total ? `Comparing files, ${result.done} of ${result.total}…` : "Looking through your folders…"
        if (result.state === "idle")
            return "Finds identical files in your library folders and in Downloads."
        const cloud = result.onlineOnly ? ` Left out because they are only online: ${result.onlineOnly}.` : ""
        const found = result.groups.length === 1 ? " One of them has copies."
            : result.groups.length ? ` ${result.groups.length} of them have copies.` : " No duplicates."
        const away = App.missing.length ? ` Not searched because it isn't there: ${App.missing.map(folder => folder.split("\\").pop() || folder).join(", ")}.` : ""
        const ticks = result.groups.some(group => group.files.slice(1).some(file => file.surplus))
            ? ` Ticked are only copies in ${App.folderLabel(App.options.watchFolder)} and ones named like a copy, such as “Report (1)”.` : ""
        return `${count(result.files)} checked.` + found + cloud + away + ticks
    }

    onResultChanged: {
        if (result.state === "scanning") {  // the property `scanning` may not have caught up yet
            awaiting = true
            confirming = false
        } else if (awaiting) {
            awaiting = false
            select(false)
        }
    }
    onConfirmingChanged: {
        armed = false
        arming.restart()
    }
    onVisibleChanged: if (!visible) confirming = false
    Timer {
        id: arming
        interval: 600
        onTriggered: duplicates.armed = true
    }
    Component.onCompleted: {
        if (result.state === "idle")
            App.scan()
        else
            select(false)
        awaiting = result.state === "scanning"
    }

    PageTitle {
        id: title
        text: "Duplicates"
        x: 24
        y: 18
    }
    PushButton {
        anchors { right: parent.right; rightMargin: 24; verticalCenter: title.verticalCenter }
        text: duplicates.scanning ? "Stop" : "Scan again"
        enabled: duplicates.result.state !== "removing"
        onClicked: duplicates.scanning ? App.cancelScan() : App.scan()
    }
    Label {
        id: status
        anchors { top: title.bottom; topMargin: 4; left: parent.left; right: parent.right; leftMargin: 24; rightMargin: 24 }
        text: [duplicates.result.note, duplicates.summary()].filter(s => s).join(" ")
        font.pixelSize: 13
        wrapMode: Text.Wrap
    }

    ListView {
        id: groups
        anchors { top: status.bottom; topMargin: 12; left: parent.left; right: parent.right; bottom: bar.top }
        clip: true
        spacing: 10
        leftMargin: 24
        topMargin: 2
        bottomMargin: 14
        model: duplicates.scanning ? [] : duplicates.result.groups
        boundsBehavior: Flickable.StopAtBounds
        T.ScrollBar.vertical: Scroller {}
        delegate: Rectangle {
            id: group
            required property var modelData
            readonly property int keeping: modelData.files.filter(file => !duplicates.chosen[file.path]).length
            width: ListView.view.width - 48
            height: column.implicitHeight + 16
            radius: 8
            color: Theme.card
            border.color: Theme.line
            Column {
                id: column
                x: 12
                y: 8
                width: parent.width - 24
                RowLayout {
                    width: parent.width
                    height: 34
                    spacing: 10
                    FileIcon { kind: group.modelData.kind; size: 1.2 }
                    Label {
                        Layout.fillWidth: true
                        text: group.modelData.name
                        color: Theme.text
                        font.pixelSize: 14
                        font.weight: Font.DemiBold
                        elide: Text.ElideMiddle
                    }
                    Label { text: `${group.modelData.files.length} copies, ${group.modelData.sizeText} each` }
                }
                Repeater {
                    model: group.modelData.files
                    RowLayout {
                        id: copy
                        required property var modelData
                        readonly property bool unwanted: !!duplicates.chosen[modelData.path]
                        width: column.width
                        height: 30
                        spacing: 6
                        HoverHandler { id: over }
                        Tick {
                            checked: copy.unwanted
                            // One copy always has to stay.
                            enabled: copy.unwanted || group.keeping > 1
                            Accessible.name: `Delete ${copy.modelData.path}`
                            onToggled: duplicates.chosen = Object.assign({}, duplicates.chosen,
                                                                         { [copy.modelData.path]: checked })
                        }
                        Label {
                            text: copy.modelData.name
                            color: Theme.text
                            font.pixelSize: 13
                            font.strikeout: copy.unwanted
                            elide: Text.ElideMiddle
                            Layout.maximumWidth: column.width * 0.42
                        }
                        Label {
                            Layout.fillWidth: true
                            text: copy.modelData.where
                            elide: Text.ElideLeft
                            horizontalAlignment: Text.AlignLeft
                        }
                        Label { text: copy.unwanted ? "" : "Stays"; color: Theme.good }
                        GlyphButton {
                            opacity: over.hovered || activeFocus ? 1 : 0
                            glyph: "\uE838"
                            text: "Show in folder"
                            onClicked: App.reveal(copy.modelData.path)
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        id: bar
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: duplicates.result.groups.length && !duplicates.scanning ? 62 : 0
        visible: height > 0
        color: Theme.window
        Rectangle { width: parent.width; height: 1; color: Theme.line }
        RowLayout {
            anchors { fill: parent; leftMargin: 24; rightMargin: 24 }
            spacing: 8
            Label {
                Layout.fillWidth: true
                text: duplicates.result.state === "removing" ? "Moving them to the Recycle Bin…" : duplicates.confirming
                    ? `Move ${duplicates.count(duplicates.totals.files)} to the Recycle Bin? Right before that, each one is compared once more with the copy that stays.`
                    : `${duplicates.count(duplicates.totals.files)} selected, ${App.sizeText(duplicates.totals.bytes)}`
                color: Theme.text
                font.pixelSize: 13
                wrapMode: Text.Wrap
            }
            LinkButton {
                visible: !duplicates.confirming && duplicates.totals.files < duplicates.totals.extra
                enabled: duplicates.result.state !== "removing"
                text: "Tick all copies"
                onClicked: duplicates.select(true)
            }
            PushButton {
                visible: duplicates.confirming
                text: "Cancel"
                onClicked: duplicates.confirming = false
            }
            PushButton {
                primary: true
                enabled: duplicates.totals.files > 0 && duplicates.result.state !== "removing"
                    && (duplicates.armed || !duplicates.confirming)
                text: duplicates.confirming ? "Move them" : "Move to Recycle Bin"
                onClicked: {
                    if (duplicates.confirming)
                        App.removeCopies(Object.keys(duplicates.chosen).filter(path => duplicates.chosen[path]))
                    duplicates.confirming = !duplicates.confirming
                }
            }
        }
    }
}
