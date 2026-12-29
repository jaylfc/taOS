// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The left column: one row per machine. Name, role and on or away are all words.
Item {
    id: root
    required property var machines
    property string page: "machines"
    signal pageChosen(string id)
    signal addAsked()

    SideList {
        anchors.fill: parent
        title: qsTr("Machines")
        actionGlyph: "refresh"
        actionName: qsTr("Refresh machines")
        searchable: false
        onAction: root.machines.refresh()

        Segmented {
            objectName: "clusterPages"
            Layout.fillWidth: true
            Layout.bottomMargin: Look.space2
            accessibleName: qsTr("Machines or devices")
            currentId: root.page
            model: [
                {id: "machines", text: qsTr("Machines")},
                {id: "devices", text: qsTr("Devices")}
            ]
            onActivated: function(id) { Qt.callLater(function() { root.pageChosen(id) }) }
        }

        StatusBanner {
            objectName: "addNoticeBanner"
            Layout.fillWidth: true
            text: root.machines.addNotice
            tone: "success"
            glyph: "check-circle"
        }

        PillButton {
            objectName: "addComputerBtn"
            Layout.fillWidth: true
            Layout.topMargin: Look.space3
            Layout.bottomMargin: Look.space2
            visible: root.machines.admin
            big: true
            glyph: "plus"
            text: qsTr("Add a computer")
            onClicked: root.addAsked()
        }

        StatusBanner {
            objectName: "awayBanner"
            Layout.fillWidth: true
            text: root.machines.loaded && root.machines.errorText !== "" ? root.machines.errorText : ""
            tone: "warning"
            glyph: "wifi-off"
            actionText: text !== "" ? qsTr("Try again") : ""
            onAction: root.machines.refresh()
        }

        Item {
            objectName: "listSkeleton"
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.machines.loading && !root.machines.loaded
            Column {
                anchors.fill: parent
                spacing: Look.space2
                Repeater {
                    model: 4
                    Skeleton {
                        width: parent.width
                        height: Look.phoneRoom(Window.width) ? 64 : 54
                        radius: Look.radiusRow
                    }
                }
            }
        }

        // On a wide window the same states sit in the detail pane. Here they fill a narrow window.
        EmptyState {
            objectName: "emptyMachines"
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: Look.isCompact(Window.width) && root.machines.loaded && root.machines.count === 0 && root.machines.errorText === ""
            glyph: "server"
            title: qsTr("No machines yet")
            detail: qsTr("A machine shows up here after it joins the cluster.")
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: Look.isCompact(Window.width) && !root.machines.loaded && !root.machines.loading && root.machines.errorText !== ""
            spacing: Look.space4
            EmptyState {
                objectName: "loadError"
                Layout.fillWidth: true
                Layout.fillHeight: true
                glyph: root.machines.errorKind === "network" ? "wifi-off" : "alert"
                tone: "warning"
                title: root.machines.errorKind === "network" ? qsTr("Can't reach the controller") : qsTr("The machine list did not load")
                detail: root.machines.errorText
            }
            PillButton {
                text: qsTr("Try again")
                accessibleName: qsTr("Try again")
                big: true
                Layout.alignment: Qt.AlignHCenter
                Layout.bottomMargin: Look.space5
                onClicked: root.machines.refresh()
            }
        }

        Flickable {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.machines.loaded && root.machines.count > 0
            clip: true
            contentHeight: column.implicitHeight
            flickableDirection: Flickable.VerticalFlick
            boundsBehavior: Flickable.StopAtBounds

            Column {
                id: column
                width: parent.width
                spacing: 2
                Repeater {
                    model: root.machines.machines
                    delegate: Column {
                        required property var modelData
                        width: column.width
                        readonly property var row: modelData
                        PersonRow {
                            required property var modelData
                            modelData: row
                            objectName: "machine_" + modelData.id
                            width: parent.width
                            name: modelData.name
                            wrapWords: true
                            status: modelData.role
                            time: modelData.presenceWords
                            glyph: modelData.glyph
                            offline: modelData.offline
                            agentColor: Look.fillHue(modelData.hue)
                            selected: root.machines.selectedId === modelData.id
                            onClicked: root.machines.select(modelData.id)
                        }
                    }
                }
            }
        }
    }
}
