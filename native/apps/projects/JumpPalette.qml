// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Ctrl+K: jump to a card by its id or by words of its title.
C.Popup {
    id: root
    required property var engine
    signal chosen(string id)
    objectName: "jumpPalette"
    modal: true
    dim: true
    focus: true
    padding: 10
    width: Math.min(520, parent ? parent.width - 32 : 520)
    x: parent ? (parent.width - width) / 2 : 0
    y: 70
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    C.Overlay.modal: Rectangle { color: Look.scrim }
    property var hits: engine.jumpMatches(field.text)
    property int current: 0
    onOpened: { field.text = ""; current = 0; field.forceActiveFocus() }
    background: Rectangle { radius: Look.radiusCard; color: Look.ground; border.width: 1; border.color: Look.hairline }
    function pick() { if (hits.length > 0) { root.close(); root.chosen(hits[Math.min(current, hits.length - 1)].id) } }
    contentItem: ColumnLayout {
        spacing: 6
        TaosField {
            id: field
            objectName: "jumpField"
            Layout.fillWidth: true
            placeholderText: qsTr("Jump to a card by id or title")
            accessibleName: qsTr("Jump to a card")
            onTextChanged: { root.hits = root.engine.jumpMatches(text); root.current = 0 }
            Keys.onDownPressed: root.current = Math.min(root.hits.length - 1, root.current + 1)
            Keys.onUpPressed: root.current = Math.max(0, root.current - 1)
            onAccepted: root.pick()
        }
        Repeater {
            model: root.hits
            delegate: C.ItemDelegate {
                id: row
                required property var modelData
                required property int index
                Layout.fillWidth: true
                implicitHeight: 36
                hoverEnabled: true
                Accessible.role: Accessible.ListItem
                Accessible.name: modelData.title
                onClicked: { root.current = index; root.pick() }
                background: Rectangle { radius: 6; color: root.current === row.index ? Look.selection : row.hovered ? Look.hover : "transparent" }
                contentItem: RowLayout {
                    spacing: 10
                    TaosText { text: row.modelData.id; font.family: Look.monoFamily; color: Look.textTertiary; font.pixelSize: Look.small }
                    TaosText { Layout.fillWidth: true; text: row.modelData.title; elide: Text.ElideRight }
                    TaosText { text: row.modelData.status; color: Look.textSecondary; font.pixelSize: Look.small }
                }
            }
        }
        TaosText { visible: field.text !== "" && root.hits.length === 0; text: qsTr("No card matches"); color: Look.textTertiary; Layout.margins: 6 }
    }
}
