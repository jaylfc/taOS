// SPDX-License-Identifier: AGPL-3.0-or-later
// Devices: the machines of the cluster, as the controller lists them.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

PageScroll {
    id: page
    objectName: "page_devices"
    property var eng
    title: qsTr("Devices")

    RowLayout {
        Layout.fillWidth: true
        TaosText {
            Layout.fillWidth: true
            visible: page.eng.lines.devices !== ""
            text: page.eng.workers.length === 1 ? qsTr("1 worker") : qsTr("%1 workers").arg(page.eng.workers.length)
            color: Look.textSecondary
        }
        Item { Layout.fillWidth: true; visible: page.eng.lines.devices === "" }
        RoundButton { glyph: "refresh"; accessibleName: qsTr("Refresh devices"); onClicked: page.eng.refreshWorkers() }
    }
    ColumnLayout {
        visible: page.eng.lines.devices !== "" && page.eng.workers.length === 0
        Layout.fillWidth: true
        spacing: Look.space3
        EmptyState { glyph: "server"; title: qsTr("No workers registered yet"); Layout.fillWidth: true }
        PillButton {
            big: true
            glyph: "external"
            text: qsTr("How to add a worker")
            accessibleName: qsTr("How to add a worker (opens docs in your browser)")
            Layout.alignment: Qt.AlignHCenter
            onClicked: Qt.openUrlExternally("https://github.com/jaylfc/taOS#distributed-compute-cluster")
        }
    }
    Repeater {
        model: page.eng.workers
        DeviceCard { required property var modelData; worker: modelData }
    }
}
