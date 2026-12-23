// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// The Canvas tab, not built yet: it will hold the project's shared canvas. TabInfo.ready is false, so nobody sees this page.
Item {
    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: stop polling then
    required property var startupArgs
    objectName: "canvasTab"
    EmptyState { anchors.centerIn: parent; glyph: "palette"; title: qsTr("Canvas is not here yet") }
}
