// SPDX-License-Identifier: AGPL-3.0-or-later
// A section on the phone: disc, name, its short figure; opens its page.
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

C.AbstractButton {
    id: row
    property string page: ""
    property string glyph: ""
    property string hue: "grey"
    property string figure: ""
    objectName: "row_" + page
    Layout.fillWidth: true
    implicitHeight: 54
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.description: figure
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    Keys.onUpPressed: { const p = nextItemInFocusChain(false); if (p && p.parent === parent) p.forceActiveFocus(Qt.BacktabFocusReason) }
    Keys.onDownPressed: { const n = nextItemInFocusChain(true); if (n && n.parent === parent) n.forceActiveFocus(Qt.TabFocusReason) }
    background: Rectangle {
        radius: Look.radiusRow
        color: row.down ? Look.pressed : row.hovered ? Look.hover : "transparent"
        border.width: row.visualFocus ? 2 : 0
        border.color: Look.focusRing
        Rectangle { visible: row.y > 0; width: parent.width; height: 1; color: Look.hairline }
    }
    contentItem: RowLayout {
        spacing: Look.space3 + Look.space1 / 2
        Avatar { filled: true; glyph: row.glyph; agentColor: Look.fillHue(row.hue); size: Look.discRow }
        TaosText { Layout.fillWidth: true; text: row.text; font.pixelSize: Look.title; font.weight: Font.DemiBold; elide: Text.ElideRight }
        TaosText { text: row.figure; font.pixelSize: Look.line; color: Look.textSecondary; elide: Text.ElideRight
                   Layout.maximumWidth: row.width * 0.4 }
        Glyph { name: "chevron-right"; size: 16; stroke: 2; color: Look.textTertiary }
    }
}
