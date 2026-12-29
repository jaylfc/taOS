// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The panel above the AI limits island: each plan, its windows, what is left and when it comes back. It reads only
// (limitspanel.h). Keyboard: Up, Down and Tab move between the plans, Escape closes.
FocusScope {
    id: root
    objectName: "dockLimits"
    property real anchorX: 0
    property real anchorY: 0
    property string edge: "bottom"
    property real clearance: 34
    property int cur: -1                       // the plan the keyboard is on
    readonly property var plans: Limits.plans
    readonly property bool retryable: Limits.notice !== "" && ["unreachable", "error", "forbidden", "missing"].indexOf(Limits.status) >= 0

    focus: true
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("AI limits")

    function step(d) {
        var n = plans.length
        if (n === 0) return
        cur = cur < 0 ? (d > 0 ? 0 : n - 1) : (cur + d + n) % n
        var item = repeater.itemAt(cur)
        if (!item) return
        item.forceActiveFocus()
        if (item.y < flick.contentY) flick.contentY = item.y
        else if (item.y + item.height > flick.contentY + flick.height) flick.contentY = item.y + item.height - flick.height
    }
    Keys.onPressed: (e) => {
        var k = e.key
        if (k === Qt.Key_Escape) Dock.closeMenu()
        else if (k === Qt.Key_Down || k === Qt.Key_Tab) step(1)
        else if (k === Qt.Key_Up || k === Qt.Key_Backtab) step(-1)
        else if (retryable && (k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Space)) Limits.retry()
        e.accepted = true
    }

    Component.onCompleted: { forceActiveFocus(); Limits.opened() }
    Component.onDestruction: Limits.closed()

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: Dock.closeMenu()
        Accessible.ignored: true
    }

    Item {
        id: panel
        objectName: "glassPanel"
        property real radius: Math.round(28 * Theme.radiusScale)
        readonly property real room: root.height - (root.edge === "bottom" || root.edge === "top" ? root.clearance : 0) - 24
        width: Math.min(400, root.width - 24)
        height: Math.min(room, list.implicitHeight + 64)
        x: root.edge === "left" ? root.anchorX + root.clearance
         : root.edge === "right" ? root.anchorX - root.clearance - width
         : Math.max(12, Math.min(root.width - width - 12, root.anchorX - width / 2))
        y: root.edge === "bottom" ? Math.max(12, root.anchorY - root.clearance - height)
         : root.edge === "top" ? root.anchorY + root.clearance
         : Math.max(12, Math.min(root.height - height - 12, root.anchorY - height / 2))

        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; Accessible.ignored: true }
        DockGlass { anchors.fill: parent; customRadius: 28; shaped: false }

        Text {
            id: head
            x: 16; y: 16
            text: qsTr("AI limits")
            color: Theme.text
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize + 4
            font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }

        Flickable {
            id: flick
            objectName: "limitsScroll"
            x: 16
            y: 48
            width: parent.width - 32
            height: parent.height - y - 16
            contentWidth: width
            contentHeight: list.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            Column {
                id: list
                width: flick.width
                spacing: 10

                // Loading, signed out, not reachable, switched off, none: each in a sentence.
                Column {
                    visible: Limits.notice !== ""
                    width: parent.width
                    spacing: 10
                    Text {
                        objectName: "limitsNotice"
                        width: parent.width
                        text: Limits.notice
                        textFormat: Text.PlainText
                        wrapMode: Text.WordWrap
                        color: Theme.textSecondary
                        font.family: Theme.fontStack
                        font.pixelSize: Theme.fontSize + 1
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text
                    }
                    DockButton {
                        objectName: "limitsRetry"
                        visible: root.retryable
                        text: qsTr("Try again")
                        onClicked: Limits.retry()
                    }
                }

                Repeater {
                    id: repeater
                    model: root.plans.length
                    delegate: LimitsCard {
                        required property int index
                        width: list.width
                        plan: root.plans[index] || null
                        current: root.cur === index && activeFocus
                    }
                }

                Text {
                    visible: root.plans.length > 0
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: qsTr("The mark on a bar shows where even use would be now.")
                    color: Theme.textSecondary
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize - 1
                }
            }
        }
    }
}
