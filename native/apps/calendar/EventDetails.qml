// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The details of one event: a card beside it, or on a phone a sheet from below.
Item {
    id: root
    required property var engine
    property bool compact: false
    property bool shown: false
    property Item anchorItem: null
    signal closeAsked()
    signal editAsked()

    function place() {
        const room = card.parent
        if (!room)
            return
        const w = card.width, h = card.height
        let x = (room.width - w) / 2, y = (room.height - h) / 2
        if (anchorItem) {
            const p = anchorItem.mapToItem(room, 0, 0)
            x = p.x + anchorItem.width + 8
            if (x + w > room.width - 8)
                x = p.x - w - 8
            if (x < 8)
                x = Math.max(8, Math.min(room.width - w - 8, p.x + 24))
            y = p.y
        }
        card.x = Math.round(x)
        card.y = Math.round(Math.max(8, Math.min(room.height - h - 8, y)))
    }
    function sync() {
        if (shown && !compact) {
            sheet.close()
            card.open()
            Qt.callLater(place)
        } else if (shown) {
            card.close()
            sheet.open()
        } else {
            card.close()
            sheet.close()
        }
    }
    onShownChanged: sync()
    onCompactChanged: sync()
    onAnchorItemChanged: if (card.visible) Qt.callLater(place)

    C.Popup {
        id: card
        parent: C.Overlay.overlay
        width: 320
        height: parent ? Math.min(content.implicitHeight + 2 * Look.space4, parent.height - 16) : 400
        padding: Look.space4
        focus: true
        closePolicy: C.Popup.NoAutoClose
        onOpened: { contentItem.forceActiveFocus(); root.place() }
        onHeightChanged: if (visible) Qt.callLater(root.place)
        onWidthChanged: if (visible) Qt.callLater(root.place)
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.fast; easing.type: Look.ease } }
        background: Rectangle {
            objectName: "cal.popover"
            radius: Look.radiusCard
            color: Look.raised
            border.width: 1
            border.color: Look.glassStroke
        }
        contentItem: FocusScope {
            Accessible.role: Accessible.Dialog
            Accessible.name: qsTr("Event details")
            Flickable {
                anchors.fill: parent
                contentHeight: content.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                C.ScrollBar.vertical: TaosScrollBar {}
                DetailsContent {
                    id: content
                    width: parent.width
                    engine: root.engine
                    onDone: root.closeAsked()
                    onEditAsked: root.editAsked()
                    onDeleteAsked: root.engine.remove(info.key)
                }
            }
        }
    }
    FormSheet {
        id: sheet
        boxName: "cal.popover"
        title: qsTr("Event details")
        onClosed: if (root.shown && root.compact) root.closeAsked()
        DetailsContent {
            id: phoneContent
            Layout.fillWidth: true
            engine: root.engine
            compact: true
            onDone: root.closeAsked()
            onEditAsked: root.editAsked()
            onDeleteAsked: root.engine.remove(info.key)
        }
    }
}
