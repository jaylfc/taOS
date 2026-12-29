// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A short number field (a memory size in GB). `edited(text)` fires when the person types.
TaosField {
    id: f
    property string label: ""
    signal edited(string value)
    pill: true
    implicitWidth: 96
    implicitHeight: 36
    color: enabled ? Look.text : Look.textTertiary
    horizontalAlignment: TextInput.AlignRight
    inputMethodHints: Qt.ImhFormattedNumbersOnly
    accessibleName: label
    onTextEdited: edited(text)
}
