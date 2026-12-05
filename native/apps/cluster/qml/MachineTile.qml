// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One machine in the Overview tiles: name, status chip, kind and last heartbeat.
Rectangle {
    id: root
    property string name: ""
    property string status: ""
    property string kind: ""
    property bool online: false
    property string asOf: ""
    property bool compact: false
    radius: Look.radiusCard
    color: Look.surface
    border.width: 1
    border.color: Look.hairline
    implicitWidth: compact ? 260 : 320
    implicitHeight: 150
    ColumnLayout {
        anchors { fill: parent; margins: 12 }
        spacing: Look.space3
        RowLayout {
            Glyph { name: "server"; size: 20; color: Look.textSecondary }
            Item { Layout.fillWidth: true }
            Chip { text: online ? qsTr("Online") : qsTr("Offline"); tone: online ? "success" : "danger" }
        }
        TaosText { text: name; font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold; elide: Text.ElideRight }
        TaosText { text: kind + (asOf !== "" ? qsTr(" · as of %1").arg(asOf) : ""); font.pixelSize: Look.small; color: Look.textTertiary; elide: Text.ElideRight }
        Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }
        TaosText { text: qsTr("Read only"); font.pixelSize: Look.caption; color: Look.textTertiary }
    }
}
