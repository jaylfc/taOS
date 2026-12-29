// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// One output or microphone as a tile: the model row of Audio.outputs or Audio.inputs.
MenuRow {
    id: od
    required property string choiceId
    required property string label
    required property string detail
    required property string icon
    required property bool active
    required property string description
    property string glyph: icon
    title: od.label
    subtitle: od.detail
    accessibleName: od.description
    emphasized: od.active
    DeviceGlyph { kind: od.glyph; anchors.centerIn: parent; color: od.glyphColor }
}
