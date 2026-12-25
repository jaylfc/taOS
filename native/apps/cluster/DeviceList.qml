// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The left column: one row per paired device, grouped by kind. Name, kind and last seen are all words.
Item {
    id: root
    required property var devices
    property string page: "devices"
    signal pageChosen(string id)

    function labelsFor(d) {
        if (d.blocked)
            return [{text: qsTr("Blocked"), tone: "red"}]
        if (d.signedOut)
            return [{text: qsTr("Signed out"), tone: "grey"}]
        return []
    }

    SideList {
        anchors.fill: parent
        title: qsTr("Devices")
        actionGlyph: "refresh"
        actionName: qsTr("Refresh devices")
        searchable: false
        onAction: root.devices.refresh()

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
            objectName: "awayBanner"
            Layout.fillWidth: true
            text: root.devices.loaded && root.devices.errorText !== "" ? root.devices.errorText : ""
            tone: "warning"
            glyph: "wifi-off"
            actionText: text !== "" ? qsTr("Try again") : ""
            onAction: root.devices.refresh()
        }

        Item {
            objectName: "listSkeleton"
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.devices.loading && !root.devices.loaded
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
            objectName: "emptyDevices"
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: Look.isCompact(Window.width) && root.devices.loaded && root.devices.count === 0 && root.devices.errorText === ""
            glyph: "radio"
            title: qsTr("No devices yet")
            detail: qsTr("A phone, watch or board shows up here after it is paired.")
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: Look.isCompact(Window.width) && !root.devices.loaded && !root.devices.loading && root.devices.errorText !== ""
            spacing: Look.space4
            EmptyState {
                objectName: "loadError"
                Layout.fillWidth: true
                Layout.fillHeight: true
                glyph: root.devices.errorKind === "network" ? "wifi-off" : "alert"
                tone: "warning"
                title: root.devices.errorKind === "network" ? qsTr("Can't reach the controller") : qsTr("The device list did not load")
                detail: root.devices.errorText
            }
            PillButton {
                text: qsTr("Try again")
                accessibleName: qsTr("Try again")
                big: true
                Layout.alignment: Qt.AlignHCenter
                Layout.bottomMargin: Look.space5
                onClicked: root.devices.refresh()
            }
        }

        Flickable {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.devices.loaded && root.devices.count > 0
            clip: true
            contentHeight: column.implicitHeight
            flickableDirection: Flickable.VerticalFlick
            boundsBehavior: Flickable.StopAtBounds

            Column {
                id: column
                width: parent.width
                spacing: 2
                Repeater {
                    model: root.devices.groups
                    delegate: Column {
                        id: groupCol
                        required property var modelData
                        readonly property var group: modelData
                        width: column.width
                        spacing: 2
                        GroupHeader {
                            id: head
                            objectName: "group_" + groupCol.group.title.replace(/ /g, "-")
                            width: parent.width
                            title: groupCol.group.title
                            count: groupCol.group.devices.length
                        }
                        Repeater {
                            model: groupCol.group.devices
                            delegate: PersonRow {
                                required property var modelData
                                objectName: "device_" + modelData.id
                                width: groupCol.width
                                visible: head.open
                                name: modelData.name
                                status: modelData.kind
                                time: (Format.tick, root.devices.seenWords(modelData.lastSeen, Date.now()))
                                glyph: modelData.glyph
                                agentColor: Look.fillHue(modelData.hue || "grey")
                                labels: root.labelsFor(modelData)
                                selected: root.devices.selectedId === modelData.id
                                onClicked: root.devices.select(modelData.id)
                            }
                        }
                    }
                }
            }
        }
    }
}
