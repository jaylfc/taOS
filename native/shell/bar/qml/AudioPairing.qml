// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// "Pair a new device", and the explicit pairing flow it opens: the only time the bar answers pairing questions.
Column {
    id: root
    property bool live: false
    property bool pairing: false
    signal asked(bool on)
    spacing: 8

    MenuRow {
        id: pairRow
        objectName: "btPairNew"
        visible: root.live && !root.pairing
        title: qsTr("Pair a new device")
        accessibleHint: qsTr("Look for headphones and speakers in pairing mode")
        onActivated: { root.asked(true); Qt.callLater(function () { done.forceActiveFocus() }) }
        DeviceGlyph { anchors.centerIn: parent; kind: "plus"; color: pairRow.glyphColor }
    }
    Column {
        visible: root.pairing && Bluetooth.powered
        width: parent.width
        spacing: 6
        Item {
            width: parent.width
            height: 32
            SectionLabel { anchors.verticalCenter: parent.verticalCenter; topPadding: 0; text: qsTr("Pair a device"); width: implicitWidth }
            Row {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                Spinner { visible: Bluetooth.discovering; running: visible; anchors.verticalCenter: parent.verticalCenter }
                PillButton {
                    id: done
                    objectName: "btPairDone"
                    text: qsTr("Done")
                    accessibleName: qsTr("Done pairing")
                    onActivated: root.asked(false)
                }
            }
        }
        BtRequestCard { objectName: "btRequest"; width: parent.width }
        PanelNote { text: qsTr("Put the device in pairing mode (often by holding its power or pairing button until a light flashes), close to this computer.") }
        Repeater {
            model: root.pairing ? Bluetooth.nearby : null
            delegate: MenuRow {
                id: nd
                required property string path
                required property string name
                required property bool busy
                required property string description
                objectName: "btNearby"
                title: nd.name
                subtitle: nd.busy ? qsTr("Pairing…") : qsTr("Not paired")
                accessibleName: nd.description
                accessibleHint: qsTr("Press Enter to pair")
                actionText: qsTr("Pair")
                actionAlways: true
                onActivated: if (!nd.busy) Bluetooth.pair(nd.path)
                onActionTriggered: if (!nd.busy) Bluetooth.pair(nd.path)
                DeviceGlyph { anchors.centerIn: parent; kind: "bluetooth"; color: nd.glyphColor }
                trailing: [ Spinner { visible: nd.busy; running: nd.busy } ]
            }
        }
        PanelNote { visible: Bluetooth.nearbyCount === 0; text: qsTr("Looking for devices…") }
    }
}
