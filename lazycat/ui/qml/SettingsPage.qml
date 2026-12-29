import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import LazyCat

Flickable {
    id: page
    readonly property var options: App.options
    property bool replacingKey: false
    property string keyProblem: ""
    // Whether Claude works without a key of the app's own
    readonly property bool borrowed: !options.hasKey && options.signIn && App.claude.state === "ok"

    function look() {
        if (visible && !options.hasKey && options.signIn && App.claude.state === "")
            App.checkClaude()
    }
    onVisibleChanged: look()
    Component.onCompleted: look()

    // After removing a folder the next one moves up, right under a second click.
    Timer { id: pause; interval: 600 }

    contentHeight: content.implicitHeight + 60
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    T.ScrollBar.vertical: Scroller {}

    function saveKey() {
        keyProblem = App.saveKey(key.text)
        if (keyProblem) {
            key.forceActiveFocus()
            return
        }
        key.text = ""
        replacingKey = false
    }

    component Heading: Label {
        Layout.topMargin: 16
        color: Theme.text
        font.pixelSize: 14
        font.weight: Font.DemiBold
    }

    ColumnLayout {
        id: content
        x: 24
        y: 18
        width: Math.min(page.width - 48, 760)
        spacing: 6

        PageTitle { text: "Settings" }

        Heading { text: "Folders" }
        SettingRow {
            title: "Watch for new files in"
            about: page.options.watchFolder
            PushButton {
                text: "Change"
                onClicked: App.setWatchFolder(App.pickFolder("Watch this folder for new files", page.options.watchFolder))
            }
        }
        Repeater {
            model: page.options.libraryFolders
            SettingRow {
                id: library
                required property string modelData
                title: "Sort into"
                about: modelData
                GlyphButton {
                    glyph: "\uE711"
                    text: "Stop using this folder"
                    enabled: !pause.running
                    onClicked: {
                        pause.start()
                        App.removeLibraryFolder(library.modelData)
                    }
                }
            }
        }
        PushButton {
            glyph: "\uE710"
            text: "Add a folder to sort into"
            onClicked: App.addLibraryFolder(App.pickFolder("Sort files into this folder", ""))
        }

        Heading { text: "Claude" }
        SettingRow {
            title: "API key"
            about: page.options.hasKey ? "Kept in Windows Credential Manager."
                : page.borrowed ? "None saved. The app uses the sign-in to Claude it found on this computer."
                : "Without a key, suggestions are only guesses based on folder names."
            PushButton {
                visible: page.options.hasKey && !page.replacingKey
                text: "Replace"
                onClicked: {
                    page.replacingKey = true
                    key.forceActiveFocus()
                }
            }
            PushButton {
                visible: page.options.hasKey && !page.replacingKey
                text: "Remove"
                onClicked: page.keyProblem = App.removeKey()
            }
            PushButton {
                visible: page.borrowed
                text: "Don't use it"
                onClicked: App.setOption("sign_in", false)
            }
            PushButton {
                visible: !page.options.hasKey && !page.options.signIn
                text: "Look for a sign-in"
                hint: "Use the one other programs on this computer have for Claude, if there is one"
                onClicked: App.setOption("sign_in", true)
            }
        }
        RowLayout {
            visible: !page.options.hasKey || page.replacingKey
            Layout.fillWidth: true
            spacing: 6
            TextBox {
                id: key
                view: page
                Layout.fillWidth: true
                echoMode: TextInput.Password
                placeholderText: "Paste your key from platform.claude.com"
                problem: page.keyProblem
                onTextEdited: page.keyProblem = ""
                onAccepted: page.saveKey()
            }
            PushButton {
                primary: true
                enabled: key.text.trim() !== ""
                text: "Save"
                onClicked: page.saveKey()
            }
            PushButton {
                visible: page.replacingKey
                text: "Cancel"
                onClicked: { page.replacingKey = false; page.keyProblem = ""; key.text = "" }
            }
        }
        Problem { text: page.keyProblem; Layout.fillWidth: true }
        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                Layout.leftMargin: 2
                text: App.claude.text || "Not checked yet."
                color: App.claude.state === "ok" ? Theme.good
                    : ["", "checking"].includes(App.claude.state) ? Theme.faint : Theme.bad
                font.pixelSize: 13
                wrapMode: Text.Wrap
            }
            LinkButton {
                enabled: App.claude.state !== "checking"
                text: "Check the connection"
                onClicked: App.checkClaude()
            }
        }
        Repeater {
            model: page.options.models
            T.RadioButton {
                id: model
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: 40
                hoverEnabled: true
                text: modelData.name
                Accessible.name: `${text}. ${modelData.about}`
                checked: page.options.model === modelData.id
                onClicked: App.setOption("model", modelData.id)
                indicator: Rectangle {
                    x: 14
                    anchors.verticalCenter: parent.verticalCenter
                    width: 18; height: 18; radius: 9
                    color: model.checked ? Theme.accent : Theme.field
                    border.width: model.checked ? 0 : 1
                    border.color: Theme.strongLine
                    Rectangle {
                        visible: model.checked
                        anchors.centerIn: parent
                        width: 8; height: 8; radius: 4
                        color: Theme.accentInk
                    }
                }
                contentItem: Row {
                    leftPadding: 44
                    spacing: 10
                    Text {
                        textFormat: Text.PlainText
                        text: model.text
                        color: Theme.text
                        font.pixelSize: 14
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Label {
                        text: model.modelData.about
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                background: Rectangle {
                    radius: Theme.radius
                    color: model.hovered ? Theme.hover : "transparent"
                    border.color: Theme.line
                    FocusRing { visible: model.visualFocus }
                }
            }
        }

        Heading { text: "Behaviour" }
        SettingRow {
            title: "Open the panel when a file needs an answer"
            about: "Otherwise you get a notification. Full-screen apps are never interrupted."
            Toggle {
                checked: page.options.popup
                onToggled: App.setOption("popup", checked)
                Accessible.name: "Open the panel when a file needs an answer"
            }
        }
        SettingRow {
            title: "Start with Windows"
            about: "Waits in the tray until something is downloaded."
            Toggle {
                checked: page.options.autostart
                onToggled: App.setOption("autostart", checked)
                Accessible.name: "Start with Windows"
            }
        }
        SettingRow {
            title: "Appearance"
            SegmentBar {
                implicitWidth: 270
                value: page.options.theme
                options: [{ value: "system", text: "Like Windows" }, { value: "light", text: "Light" },
                          { value: "dark", text: "Dark" }]
                onChosen: value => App.setOption("theme", value)
            }
        }

        RowLayout {
            Layout.topMargin: 14
            Label { text: `Version ${page.options.version}`; Layout.fillWidth: true }
            LinkButton { text: "Open the log folder"; onClicked: App.openLogs() }
        }
    }
}
