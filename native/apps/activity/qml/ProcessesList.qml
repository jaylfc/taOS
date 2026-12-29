// SPDX-License-Identifier: AGPL-3.0-or-later
// The programs table (pid, user, name, processor %, memory). Up and Down move along it.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0

ColumnLayout {
    id: t
    property var processes: []
    property bool compact: false
    spacing: Look.space1
    Layout.fillWidth: true
    Accessible.role: Accessible.Table
    Accessible.name: qsTr("Top processes")

    component Head: TaosText { font.pixelSize: Look.small; color: Look.textTertiary }
    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space3
        Head { text: qsTr("PID"); Layout.preferredWidth: 68 }
        Head { text: qsTr("User"); Layout.preferredWidth: 72; visible: !t.compact }
        Head { text: qsTr("Name"); Layout.fillWidth: true }
        Head { text: qsTr("Processor"); horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 64 }
        Head { text: qsTr("Memory"); horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 72 }
    }
    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Look.hairline }
    ListView {
        id: list
        Layout.fillWidth: true
        Layout.preferredHeight: contentHeight
        interactive: false
        activeFocusOnTab: true
        keyNavigationEnabled: true
        model: t.processes
        delegate: Rectangle {
            id: row
            required property var modelData
            required property int index
            width: ListView.view.width
            height: 34
            radius: Look.radiusControl
            color: list.activeFocus && list.currentIndex === index ? Look.selection : "transparent"
            Accessible.role: Accessible.Row
            Accessible.name: qsTr("%1, process %2, %3 percent CPU, %4").arg(modelData.name).arg(modelData.pid)
                             .arg(Math.round(modelData.cpu_percent)).arg(Fmt.mb(modelData.rss_mb))
            RowLayout {
                anchors.fill: parent
                spacing: Look.space3
                TaosText { text: row.modelData.pid; tabular: true; color: Look.textTertiary; Layout.preferredWidth: 68 }
                TaosText { text: row.modelData.user; visible: !t.compact; color: Look.textSecondary; Layout.preferredWidth: 72; elide: Text.ElideRight }
                TaosText { text: row.modelData.name; Layout.fillWidth: true; elide: Text.ElideRight }
                TaosText { text: Math.round(row.modelData.cpu_percent) + " %"; tabular: true; color: Look.textSecondary
                           horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 64 }
                TaosText { text: Fmt.mb(row.modelData.rss_mb); tabular: true; horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 72 }
            }
        }
    }
}
