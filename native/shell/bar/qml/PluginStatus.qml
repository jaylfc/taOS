// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A plugin's status line: its text with {key} filled from the engine's state.
Text {
    property var face: null
    property var spec: ({})
    objectName: "plugin_status"
    height: implicitHeight
    text: face && face.revision >= 0 ? face.fill(spec.text || "") : ""
    textFormat: Text.PlainText
    wrapMode: Text.WordWrap
    color: Theme.textSecondary
    font.family: Theme.fontStack; font.pixelSize: 12; font.weight: Font.Medium
    Accessible.role: Accessible.StaticText
    Accessible.name: text
}
