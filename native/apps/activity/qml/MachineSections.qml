// SPDX-License-Identifier: AGPL-3.0-or-later
// The other machines of the cluster, each with its own figures. Nothing when the controller is the only one.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

ColumnLayout {
    id: root
    property var eng
    property bool admin: false
    readonly property var others: eng.devices.filter(function (d) { return d.role !== "controller" })
    visible: others.length > 0
    Layout.fillWidth: true
    spacing: Look.space3

    TaosText {
        objectName: "devicesError"
        visible: text !== ""
        Layout.fillWidth: true
        text: root.eng.devicesError
        color: Look.textSecondary
        wrapMode: Text.Wrap
    }
    GridLayout {
        Layout.fillWidth: true
        columns: root.width >= 1100 ? 2 : 1
        columnSpacing: Look.space4
        rowSpacing: Look.space3
        Repeater {
            model: root.others.length   // not the list: new figures must not build the sections again
            DeviceSection {
                required property int index
                device: root.others[index]
                eng: root.eng
                admin: root.admin
                Layout.preferredWidth: 1    // two columns of the same width
                Layout.alignment: Qt.AlignTop
            }
        }
    }
}
