import QtQuick

// Scrolls along when the Tab key moves on to something that is out of sight.
// `item` is whatever has the keyboard.
QtObject {
    property Item item
    onItemChanged: Qt.callLater(follow)

    function follow() {
        if (!item || ![Qt.TabFocusReason, Qt.BacktabFocusReason].includes(item.focusReason))
            return  // a click on something half visible mustn't move it away
        for (let view = item.parent; view; view = view.parent) {
            if (!(view instanceof Flickable))
                continue
            const top = item.mapToItem(view.contentItem, 0, 0).y
            const first = view.originY - view.topMargin
            const last = Math.max(first, view.originY + view.contentHeight + view.bottomMargin - view.height)
            if (view.contentY > top - 10)
                view.contentY = Math.max(first, top - 10)
            else if (view.contentY < top + item.height + 10 - view.height)
                view.contentY = Math.min(last, top + item.height + 10 - view.height)
            return
        }
    }
}
