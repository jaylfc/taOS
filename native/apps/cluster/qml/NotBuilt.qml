// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Honest placeholder for a section whose engine is not built yet: shown, never
// hidden and never faked (spec section 6 rule), with no dead buttons.
ColumnLayout {
    id: root
    property string section: ""
    Layout.fillWidth: true
    Layout.fillHeight: true
    anchors.centerIn: parent
    width: Math.min(parent.width - 48, 420)
    spacing: Look.space3
    EmptyState {
        Layout.fillWidth: true
        glyph: "puzzle"
        tone: "warning"
        title: qsTr("Not built yet")
        detail: qsTr("The %1 section's engine is not built. It will show %2 here.").arg(root.section, root.section === "Apps and groups" ? qsTr("where your apps and groups live") : qsTr("its data"))
    }
}
