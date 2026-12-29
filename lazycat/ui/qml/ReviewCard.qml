import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import QtQuick.Window
import LazyCat

// One suggestion: where the file should go, and everything needed to change that.
Item {
    id: review
    readonly property var file: App.card
    property int loaded: -1
    property string suggested  // the folder in the suggestion
    property string action: "move"  // move, new or delete
    property string folder
    property string subfolder
    property string filename
    property string renameTo
    property bool renaming: false
    property bool tried: false
    property var problems: ({})
    // The next card can appear right under the pointer. Until it has been
    // there for a moment, a second click must not approve it unseen.
    property bool settled: false
    readonly property bool usable: settled && !file.busy

    onFileChanged: {
        if (file.action === undefined)
            loaded = -1  // a file that is looked at again comes back with another suggestion
        else if (file.id !== loaded)
            load()
        else if (file.folder !== suggested) {  // it has another name now
            if (folder === suggested)
                folder = file.folder
            suggested = file.folder
        }
    }
    onVisibleChanged: if (!visible) all.close()

    function load() {
        loaded = file.id
        action = file.action
        folder = suggested = file.folder
        subfolder = file.subfolder
        filename = file.filename
        renameTo = file.renameTo
        renaming = file.renameTo !== ""
        problems = {}
        tried = false
        folderBox.close()
        parentBox.close()
        page.contentY = 0
        settled = false
        pause.restart()
        if (Window.activeFocusItem instanceof TextInput)
            review.forceActiveFocus()  // what's still being typed is meant for the file before
    }
    function back() {
        const listed = all.visible
        all.close()
        return listed
    }
    function choice() {
        return { action: action, folder: folder, subfolder: subfolder, filename: filename,
                 renameTo: renaming ? renameTo : "" }
    }
    function recheck() {
        if (tried)
            problems = App.check(choice())
    }
    function approve() {
        if (!usable)
            return
        tried = true
        recheck()
        if (Object.keys(problems).length === 0) {
            App.approve(choice())
            return
        }
        const field = problems.folder ? (action === "new" ? parentBox : folderBox)
            : problems.subfolder ? subfolderBox : problems.renameTo ? renameBox : filenameBox
        field.forceActiveFocus()
        page.reveal(field)
    }

    Timer {
        id: pause
        interval: 450
        onTriggered: review.settled = true
    }

    FileHeader {
        id: header
        visible: !all.visible
        width: parent.width
        extra: LinkButton {
            visible: App.sureCount > 1
            enabled: review.usable
            Layout.rightMargin: -6
            implicitHeight: 20
            size: 12
            text: `Approve all ${App.sureCount}`
            onClicked: all.open()
        }
    }

    Flickable {
        id: page
        visible: !all.visible
        anchors { top: header.bottom; topMargin: 9; bottom: footer.top; bottomMargin: 9 }
        width: parent.width + 9
        contentWidth: width
        contentHeight: form.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        T.ScrollBar.vertical: Scroller {}

        function reveal(field) {
            const wanted = field.y + field.height + 24 - height
            contentY = Math.max(0, Math.min(contentHeight - height, Math.max(contentY, wanted)))
        }

        ColumnLayout {
            id: form
            width: parent.width - 9
            spacing: 3

            component FieldLabel: Label { Layout.topMargin: 5 }

            Banner {
                Layout.fillWidth: true
                Layout.bottomMargin: 6
                visible: text !== ""
                tone: "bad"
                title: "That didn't work"
                text: review.file.error ?? ""
            }
            Banner {
                readonly property bool twin: !!review.file.original
                readonly property bool guess: review.file.source === "offline"
                Layout.fillWidth: true
                Layout.bottomMargin: 6
                tone: twin || !review.file.sure ? "warn" : "plain"
                title: twin ? "You already have this exact file"
                    : guess ? "Only a guess"
                    : review.file.sure ? "" : "Not sure about this one"
                text: (twin ? review.file.originalLabel : review.file.reason) ?? ""
                link: twin ? "Show" : !guess ? "" : App.claude.needsSettings ? "Settings" : "Ask again"
                onLinkClicked: twin ? App.reveal(review.file.original)
                    : App.claude.needsSettings ? App.openDashboard("settings") : App.askAgain()
            }

            SegmentBar {
                Layout.fillWidth: true
                value: review.action
                options: [{ value: "move", text: "Folder" }, { value: "new", text: "New folder" },
                          { value: "delete", text: "Recycle Bin" }]
                onChosen: value => { review.action = value; review.recheck() }
            }

            // An existing folder
            RowLayout {
                visible: review.action === "move"
                Layout.fillWidth: true
                Layout.topMargin: 5
                Layout.preferredHeight: 17
                Label { text: "Move to"; Layout.fillWidth: true }
                LinkButton {
                    // Only for folders the app made itself.
                    visible: !review.renaming && review.folder !== "" && App.isOwnFolder(review.folder)
                    implicitHeight: 20
                    size: 12
                    text: "Rename this folder"
                    onClicked: {
                        review.renameTo = review.folder.split("\\").pop()
                        review.renaming = true
                    }
                }
            }
            FolderBox {
                id: folderBox
                visible: review.action === "move"
                Layout.fillWidth: true
                label: "Move to"
                folder: review.folder
                problem: review.problems.folder ?? ""
                onPicked: path => {
                    if (path !== review.folder)
                        review.renaming = false
                    review.folder = path
                    review.recheck()
                }
            }
            FieldLabel { visible: renameBox.visible; text: "And rename that folder to" }
            TextBox {
                id: renameBox
                visible: review.action === "move" && review.renaming
                Layout.fillWidth: true
                label: "New name for the folder"
                view: page
                text: review.renameTo
                problem: review.problems.renameTo ?? ""
                onTextEdited: { review.renameTo = text; review.recheck() }
                onAccepted: review.approve()
            }

            // A new folder inside an existing one
            FieldLabel { visible: review.action === "new"; text: "Make a folder in" }
            FolderBox {
                id: parentBox
                visible: review.action === "new"
                Layout.fillWidth: true
                label: "Make a folder in"
                folder: review.folder
                problem: review.problems.folder ?? ""
                onPicked: path => { review.folder = path; review.recheck() }
            }
            FieldLabel { visible: review.action === "new"; text: "Called (use / for a folder in a folder)" }
            TextBox {
                id: subfolderBox
                visible: review.action === "new"
                Layout.fillWidth: true
                label: "Name of the new folder"
                view: page
                text: review.subfolder
                placeholderText: "Finance/Invoices"
                problem: review.problems.subfolder ?? ""
                onTextEdited: { review.subfolder = text; review.recheck() }
                onAccepted: review.approve()
            }
            Problem {
                Layout.fillWidth: true
                text: review.action === "delete" ? "" : review.problems.folder ?? review.problems.subfolder
                    ?? review.problems.renameTo ?? ""
            }

            // The file's name
            FieldLabel { visible: review.action !== "delete"; text: "File name" }
            TextBox {
                id: filenameBox
                visible: review.action !== "delete"
                Layout.fillWidth: true
                label: "File name"
                view: page
                text: review.filename
                problem: review.problems.filename ?? ""
                onTextEdited: { review.filename = text; review.recheck() }
                onAccepted: review.approve()
            }
            Problem {
                Layout.fillWidth: true
                text: review.action === "delete" ? "" : review.problems.filename ?? ""
            }

            Label {
                visible: review.action === "delete"
                Layout.fillWidth: true
                Layout.topMargin: 8
                text: review.file.original
                    ? "This copy goes to the Recycle Bin. The other one stays where it is."
                    : "The file goes to the Recycle Bin. You can still undo that."
                font.pixelSize: 13
                wrapMode: Text.Wrap
            }
        }
    }

    RowLayout {
        id: footer
        visible: !all.visible
        anchors.bottom: parent.bottom
        width: parent.width
        spacing: 8
        PushButton {
            Layout.preferredWidth: 96
            enabled: review.usable
            text: "Skip"
            hint: "Leave the file where it is"
            onClicked: App.skip()
        }
        PushButton {
            Layout.fillWidth: true
            enabled: review.usable
            primary: true
            text: "Approve"
            onClicked: review.approve()
        }
    }

    ApproveAll {
        id: all
        anchors.fill: parent
    }
}
