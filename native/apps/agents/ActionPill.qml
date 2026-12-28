// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The shared quiet pill, with its words and glyph in the danger colour for an
// action that takes something away: the shared pill has no such variant.
PillButton {
    id: root
    property bool danger: false
    readonly property color ink: !enabled ? Look.disabledText : solid ? Look.accentText : danger ? Look.danger : Look.text
    big: true
    implicitWidth: Math.max(72, line.implicitWidth + 30)
    contentItem: Item {
        implicitWidth: line.implicitWidth
        implicitHeight: line.implicitHeight
        RowLayout {
            id: line
            anchors.centerIn: parent
            spacing: 7
            Glyph { visible: root.glyph !== ""; name: root.glyph; size: 15; stroke: 2; color: root.ink }
            TaosText { text: root.text; font.pixelSize: Look.line; font.weight: Font.DemiBold; color: root.ink }
        }
    }
}
