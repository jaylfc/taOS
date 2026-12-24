// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// The round picture at the left of a toast: the app's icon (never stretched; the image provider cuts a full square
// round), else the app's initial, or "!" on a danger circle for a critical one. With more from the same app waiting,
// a second circle stands behind it.
Item {
    id: pic
    property string icon: ""
    property string app: ""
    property bool critical: false
    property bool stacked: false
    property color cardColor

    width: stacked ? 52 : 40
    height: 40

    Rectangle {
        objectName: "stackCircle"
        visible: pic.stacked
        x: 12
        width: 40
        height: 40
        radius: 20
        color: Theme.pressed
    }
    Rectangle { // parts the two circles
        visible: pic.stacked
        x: -3
        y: -3
        width: 46
        height: 46
        radius: 23
        color: pic.cardColor
    }
    Image {
        id: img
        width: 40
        height: 40
        source: pic.icon.length ? "image://toasticon/" + encodeURIComponent(pic.icon) + (Toasts.iconRevision ? "?r=" + Toasts.iconRevision : "") : ""
        sourceSize: Qt.size(80, 80)
        fillMode: Image.PreserveAspectFit
        smooth: true
        asynchronous: true
        visible: status === Image.Ready && implicitWidth > 1
    }
    Rectangle {
        objectName: pic.critical ? "toastBang" : "toastLetter"
        visible: !img.visible
        width: 40
        height: 40
        radius: 20
        color: pic.critical ? Theme.danger : Theme.accent
        Text {
            anchors.centerIn: parent
            text: pic.critical ? "!" : (pic.app.length ? pic.app : "?").charAt(0).toUpperCase()
            textFormat: Text.PlainText
            color: Theme.accentText
            font.family: Theme.fontDisplayStack
            font.pixelSize: Theme.fontSize + 6
            font.weight: Font.DemiBold
            Accessible.ignored: true
        }
    }
}
