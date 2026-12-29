import QtQuick

// What's wrong with the field above it. Takes no space when all is well.
Label {
    visible: text !== ""
    color: Theme.bad
    wrapMode: Text.Wrap
}
