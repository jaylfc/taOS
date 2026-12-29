// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The small name over a group of tiles.
Text {
    width: parent ? parent.width : implicitWidth
    leftPadding: 4; topPadding: 4
    textFormat: Text.PlainText
    elide: Text.ElideRight
    color: Theme.textSecondary
    font.family: Theme.fontStack; font.pixelSize: Theme.fontSize; font.weight: Font.DemiBold
    Accessible.role: Accessible.Heading
    Accessible.name: text
}
