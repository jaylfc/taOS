// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Machines: the roster, read only. A row per machine with name, status, kind and
// last heartbeat; choosing a row opens its detail.
ColumnLayout {
    id: root
    property var engine
    property bool compact: false
    property string selectedName: ""
    signal machineChosen(string name, variant item)
    Layout.fillWidth: true
    Layout.fillHeight: true
    spacing: Look.space4

    Column {
        objectName: "machinesSkeleton"
        visible: engine.loading && !engine.loaded
        anchors.centerIn: parent
        spacing: Look.space3
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Loading machines")
        Repeater { model: 3; delegate: Row { spacing: 12; Skeleton { width: 220; height: 16 }; Skeleton { width: 120; height: 16 }; Skeleton { width: 80; height: 16 } } }
    }

    EmptyState {
        objectName: "machinesEmpty"
        visible: engine.loaded && engine.model.count === 0 && engine.errorText === ""
        anchors.centerIn: parent
        glyph: "server"
        title: qsTr("No machines")
        detail: qsTr("Pair a machine by address and PIN to see it here.")
    }

    ColumnLayout {
        objectName: "machinesError"
        visible: engine.errorText !== "" && !engine.loaded
        anchors.centerIn: parent
        spacing: Look.space3
        EmptyState { Layout.fillWidth: true; glyph: "alert"; tone: "danger"; title: qsTr("Could not reach the machines"); detail: engine.errorText }
        TaosButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Try again"); onClicked: engine.refresh() }
    }

    ListView {
        objectName: "machinesList"
        visible: engine.loaded && engine.model.count > 0 && engine.errorText === ""
        Layout.fillWidth: true
        Layout.fillHeight: true
        model: engine.model
        currentIndex: -1
        keyNavigationEnabled: true
        boundsBehavior: Flickable.StopAtBounds
        activeFocusOnTab: true
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Machines")
        C.ScrollBar.vertical: C.ScrollBar { policy: C.ScrollBar.AsNeeded }
        delegate: Item {
            width: list.width
            height: 56
            ListRow {
                anchors.fill: parent
                glyph: "server"
                title: model.name
                subtitle: model.online === true ? qsTr("Online") : qsTr("Offline")
                detail: model.kind + (model.asOf !== "" ? qsTr(" · as of %1").arg(model.asOf) : "")
                tone: model.online === true ? "success" : "danger"
                selected: model.name === root.selectedName
                clickable: true
                onClicked: root.machineChosen(model.name, model.item)
            }
        }
    }
}
