import QtQuick
import QtQuick.Layouts

Rectangle {
    id: banner
    property string tone: "plain"  // plain, warn or bad
    property string title: ""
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
