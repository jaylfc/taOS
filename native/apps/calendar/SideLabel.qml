// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// The small heading over a block of the sidebar or a list.
TaosText {
    font.pixelSize: Look.small
    font.weight: Font.DemiBold
    font.capitalization: Font.AllUppercase
    color: Look.textSecondary
    elide: Text.ElideRight
    Accessible.ignored: false
    Accessible.role: Accessible.Heading
    Accessible.name: text
}
