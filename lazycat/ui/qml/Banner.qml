import QtQuick
import QtQuick.Layouts

Rectangle {
    id: banner
    property string tone: "plain"  // plain, warn or bad
    property string title: ""
    property var paths: []  // a line each, and the first three are enough
    property string text: ""
    property string link: ""
    property int lines: 3
    signal linkClicked()

    implicitHeight: content.implicitHeight + 16
    radius: Theme.radius
    color: tone === "bad" ? Theme.badFill : tone === "warn" ? Theme.warnFill : Theme.plainFill

    RowLayout {
        id: content
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
        anchors.leftMargin: 10
        anchors.rightMargin: banner.link ? 4 : 10
        spacing: 4
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            Label {
                visible: text !== ""
                text: banner.title
                color: Theme.text
                font.pixelSize: 13
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            Repeater {
                model: banner.paths.slice(0, 3)
                Label {
                    id: path
                    required property string modelData
                    Layout.fillWidth: true
                    text: modelData
                    color: Theme.text
                    font.pixelSize: 13
                    elide: Text.ElideMiddle
                    HoverHandler { id: on }
                    Hint {
                        text: path.text
                        visible: on.hovered && path.truncated
                    }
                }
            }
            Label {
                id: words
                visible: text !== ""
                text: banner.text
                color: Theme.text
                font.pixelSize: 13
                wrapMode: Text.Wrap
                maximumLineCount: banner.lines
                elide: Text.ElideRight
                Layout.fillWidth: true
                HoverHandler { id: over }
                Hint {
                    text: banner.text
                    visible: over.hovered && words.truncated
                }
            }
        }
        LinkButton {
            visible: banner.link !== ""
            text: banner.link
            onClicked: banner.linkClicked()
        }
    }
}
