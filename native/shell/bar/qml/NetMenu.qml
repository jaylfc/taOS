// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The network menu: Wi-Fi, Ethernet and Bluetooth in one frosted panel that
// drops from the network icon. This window covers the whole output (a layer
// surface); the clear area around the panel catches the click that closes it.
FocusScope {
    id: root
    property int barHeight: 40
    property string barEdge: "top"          // the edge the bar or taskbar sits on: the panel opens away from it
    readonly property bool atBottom: barEdge === "bottom"
    property real anchorRight: width - 16
    readonly property string fontFamily: Theme.fontStack
    readonly property int panelWidth: 348
    property bool closing: false
    property string statusText: ""

    focus: true
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Network and Bluetooth")

    function beginClose() {
        if (closing) return
        closing = true
        col.clearSecrets()
        if (Theme.reduceMotion) MenuHost.finishClose()
        else closeAnim.start()
    }
    function moveFocus(forward) {
        var cur = root.Window.window ? root.Window.window.activeFocusItem : null
        var n = cur ? cur.nextItemInFocusChain(forward) : null
        if (n) n.forceActiveFocus()
    }
    Keys.onEscapePressed: beginClose()
    Keys.onDownPressed: moveFocus(true)
    Keys.onUpPressed: moveFocus(false)

    Component.onCompleted: {
        Network.refresh()
        root.forceActiveFocus()
        if (!Theme.reduceMotion) openAnim.start(); else panel.opacity = 1
    }

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: root.beginClose()
        Accessible.ignored: true
    }

    Item {
        id: panel
        width: root.panelWidth
        x: Math.max(8, Math.min(root.width - width - 8, root.anchorRight - width))
        readonly property real restY: root.atBottom ? root.height - root.barHeight - 6 - height : root.barHeight + 6
        y: restY
        height: Math.min(flick.contentHeight + 16, root.height - root.barHeight - 18)
        opacity: 0
        transformOrigin: root.atBottom ? Item.BottomRight : Item.TopRight
        scale: 1
        Accessible.role: Accessible.Pane
        Accessible.name: qsTr("Network and Bluetooth")

        // Swallow clicks on the panel so they do not reach the closing area.
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
        MenuPanel { anchors.fill: parent }

        ParallelAnimation {
            id: openAnim
            NumberAnimation { target: panel; property: "opacity"; from: 0; to: 1; duration: 150; easing.type: Easing.OutCubic }
            NumberAnimation { target: panel; property: "scale"; from: 0.96; to: 1; duration: 190; easing.type: Easing.OutCubic }
            NumberAnimation { target: panel; property: "y"; from: panel.restY + (root.atBottom ? 8 : -8); to: panel.restY; duration: 190; easing.type: Easing.OutCubic }
        }
        ParallelAnimation {
            id: closeAnim
            NumberAnimation { target: panel; property: "opacity"; to: 0; duration: 110; easing.type: Easing.InCubic }
            NumberAnimation { target: panel; property: "scale"; to: 0.97; duration: 110; easing.type: Easing.InCubic }
            onFinished: MenuHost.finishClose()
        }

        Flickable {
            id: flick
            anchors.fill: parent
            anchors.margins: 8
            contentWidth: width
            contentHeight: col.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height

            NetMenuBody { id: col; width: flick.width; closing: root.closing }
        }
    }

    // Spoken, not shown: state changes go to the screen reader.
    Item { id: live; width: 1; height: 1; Accessible.role: Accessible.StaticText; Accessible.name: root.statusText }
    Connections { target: Wifi; function onAnnouncement(t) { root.statusText = t; MenuHost.announce(live, t) } }
    Connections { target: Bluetooth; function onAnnouncement(t) { root.statusText = t; MenuHost.announce(live, t) } }
}
