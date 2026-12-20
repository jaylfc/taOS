// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// "Needs attention: 42 quarantined, 0 parked": a strip that opens the tray of cards the board does not list.
C.AbstractButton {
    id: root
    required property var engine
    objectName: "attentionStrip"
    implicitHeight: 40
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    visible: engine.quarantinedCount + engine.parkedCount > 0 || engine.state === "ready"
    Accessible.role: Accessible.Button
    Accessible.name: qsTr("Needs attention: %1 quarantined, %2 parked").arg(engine.quarantinedCount).arg(engine.parkedCount)
    background: Rectangle {
        radius: Look.radiusControl
        color: root.down ? Look.pressed : root.hovered ? Look.hover : Look.field
        border.width: root.visualFocus ? 2 : 1
        border.color: root.visualFocus ? Look.focusRing : engine.quarantinedCount > 0 ? Look.tint(Look.warning, 0.45) : Look.hairline
    }
    contentItem: RowLayout {
        spacing: 10
        Glyph { Layout.leftMargin: 12; name: "alert"; size: 15; stroke: 1.9
                color: root.engine.quarantinedCount > 0 ? Look.warning : Look.textTertiary }
        TaosText {
            text: qsTr("Needs attention")
            font.weight: Font.DemiBold
            font.pixelSize: Look.body
        }
        TaosText {
            text: qsTr("%1 quarantined, %2 parked").arg(root.engine.quarantinedCount).arg(root.engine.parkedCount)
            color: Look.textSecondary
            font.pixelSize: Look.body
        }
        Item { Layout.fillWidth: true }
        Glyph { Layout.rightMargin: 12; name: "chevron-right"; size: 14; stroke: 2; color: Look.textTertiary }
    }
}
