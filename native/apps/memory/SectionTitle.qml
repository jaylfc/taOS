// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The name of a part of a page.
TaosText {
    Layout.fillWidth: true
    Layout.bottomMargin: -Look.space3
    wrapMode: Text.Wrap
    font.pixelSize: Look.title
    font.weight: Font.DemiBold
    Accessible.ignored: false
    Accessible.role: Accessible.Heading
    Accessible.name: text
}
