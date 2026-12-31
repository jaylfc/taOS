// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// What can be done with a card, as a list: "Start", "Hand back", "Mark done", "Reopen". A choice that is not
// allowed stays in the list, dimmed, with the reason under it, so the person learns why. On a phone it is a
// bottom sheet (`sheet`), on a desktop a popup beside the card. Up and Down move, Return chooses, Escape closes.
C.Popup {
    id: root
    property var options: []              // [{id, text, glyph, enabled, reason, danger}]
    property string heading: ""
    property bool sheet: false
    signal chosen(string id)
    modal: sheet
    dim: sheet
    focus: true
    padding: 6
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    width: sheet ? (parent ? parent.width : 360) : 260
    x: sheet ? 0 : x
    y: sheet && parent ? parent.height - height : y
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.fast } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Look.fast } }
    property int current: 0
    onOpened: { current = firstEnabled(); list.forceActiveFocus() }
    // At `point` inside `item` (beside its start without one). A sheet always stands at the bottom.
    function openAt(item, point) {
        if (sheet) {
            x = 0
            y = Qt.binding(() => root.parent ? root.parent.height - root.height : 0)
        } else {
            const at = item.mapToItem(parent, point ? point.x : 16, point ? point.y : item.height / 2)
            x = at.x
            y = at.y
        }
        open()
    }
    function firstEnabled() { for (let i = 0; i < options.length; i++) if (options[i].enabled) return i; return 0 }
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle {
        radius: root.sheet ? 16 : Look.radiusCard
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
    }
    contentItem: ColumnLayout {
        spacing: 2
        TaosText {
            visible: root.heading !== ""
            text: root.heading
            Layout.fillWidth: true
            Layout.margins: 8
            elide: Text.ElideRight
            color: Look.textSecondary
            font.pixelSize: Look.small
            font.weight: Font.DemiBold
        }
        ListView {
            id: list
            objectName: "moveMenuList"
            Layout.fillWidth: true
            implicitHeight: contentHeight
            interactive: false
            model: root.options
            Keys.onUpPressed: root.current = Math.max(0, root.current - 1)
            Keys.onDownPressed: root.current = Math.min(root.options.length - 1, root.current + 1)
            Keys.onReturnPressed: { const o = root.options[root.current]; if (o && o.enabled) { root.close(); root.chosen(o.id) } }
            delegate: C.ItemDelegate {
                id: row
                required property var modelData
                required property int index
                width: list.width
                implicitHeight: (root.sheet ? 52 : 38) + (modelData.enabled || modelData.reason === "" ? 0 : 18)
                enabled: modelData.enabled
                hoverEnabled: true
                Accessible.role: Accessible.MenuItem
                Accessible.name: modelData.text + (!modelData.enabled && modelData.reason !== "" ? ". " + modelData.reason : "")
                onClicked: { root.close(); root.chosen(modelData.id) }
                background: Rectangle {
                    radius: Look.radiusControl
                    color: row.down ? Look.pressed : (row.hovered || root.current === row.index) ? Look.hover : "transparent"
                    border.width: root.current === row.index && list.activeFocus ? 2 : 0
                    border.color: Look.focusRing
                }
                contentItem: ColumnLayout {
                    spacing: 0
                    RowLayout {
                        spacing: 10
                        Layout.fillWidth: true
                        Glyph { name: row.modelData.glyph || "play"; size: 16; stroke: 1.9
                                color: !row.enabled ? Look.textTertiary : row.modelData.danger === true ? Look.danger : Look.text }
                        TaosText { Layout.fillWidth: true; text: row.modelData.text; font.pixelSize: Look.bodyMedium
                                   color: !row.enabled ? Look.textTertiary : row.modelData.danger === true ? Look.danger : Look.text }
                    }
                    TaosText {
                        visible: !row.modelData.enabled && row.modelData.reason !== ""
                        Layout.fillWidth: true
                        Layout.leftMargin: 26
                        text: row.modelData.reason
                        wrapMode: Text.Wrap
                        color: Look.textTertiary
                        font.pixelSize: Look.caption
                    }
                }
            }
        }
    }
}
