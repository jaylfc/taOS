// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A sentence in a panel: what is missing or why, in plain words.
Text {
    width: parent ? parent.width : implicitWidth
    leftPadding: 4; rightPadding: 4
    wrapMode: Text.WordWrap
    textFormat: Text.PlainText
    color: Theme.textSecondary
    font.family: Theme.fontStack; font.pixelSize: Theme.fontSize - 1
    Accessible.role: Accessible.StaticText
    Accessible.name: text
}
