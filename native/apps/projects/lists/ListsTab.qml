// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// The Lists tab, not built yet: it will hold the project's lists. TabInfo.ready is false, so nobody sees this page.
Item {
    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: stop polling then
    required property var startupArgs
    objectName: "listsTab"
    EmptyState { anchors.centerIn: parent; glyph: "checks"; title: qsTr("Lists is not here yet") }
}
