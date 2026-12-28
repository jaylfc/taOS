// SPDX-License-Identifier: AGPL-3.0-or-later
// A card of a page: what is put inside it stacks.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

Rectangle {
    id: panel
    default property alias content: column.data
    property int gap: Look.space2
    property int inset: Look.space4      // above and below
    Layout.fillWidth: true
    implicitHeight: column.implicitHeight + 2 * inset
    radius: Look.radiusCard
    color: Look.card
    ColumnLayout {
        id: column
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space4; topMargin: panel.inset }
        spacing: panel.gap
    }
}
