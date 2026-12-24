// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Style 1.0

// A short number field in Settings' style (a memory size in GB). `edited(text)` fires when the person types.
C.TextField {
    id: f
    TouchTarget {}
    property string label: ""
    signal edited(string value)
    implicitWidth: 88
    implicitHeight: 30
    color: enabled ? TaosStyle.text : TaosStyle.textTertiary
    placeholderTextColor: TaosStyle.textTertiary
    selectionColor: TaosStyle.selection
    selectedTextColor: TaosStyle.text
    font.family: "Inter"
    font.pixelSize: TaosStyle.bodySize
    horizontalAlignment: TextInput.AlignRight
    inputMethodHints: Qt.ImhFormattedNumbersOnly
    Accessible.name: label
    Accessible.role: Accessible.EditableText
    onTextEdited: edited(text)
    background: Rectangle {
        radius: 7
        color: TaosStyle.track
        border.width: f.activeFocus ? 2 : 1
        border.color: f.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
    }
}
