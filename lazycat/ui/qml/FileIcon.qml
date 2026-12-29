import QtQuick
import QtQuick.Window

// The pixel-art logo the cat plays with. Every art pixel covers the same whole
// number of screen pixels, close to `size` of them at 100 % scaling.
Image {
    property string kind: "other"
    property real size: 2
    readonly property real pixel: Math.max(1, Math.round(size * Screen.devicePixelRatio)) / Screen.devicePixelRatio

    source: "image://files/" + (kind || "other")
    width: 17 * pixel
    height: 19 * pixel
    smooth: false
}
