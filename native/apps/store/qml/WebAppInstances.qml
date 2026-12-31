// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Web app instances a person already has: open, rename, clone with the sign-in, clear data, remove.
ColumnLayout {
    id: root
    StableModel { id: mineStable; source: root.mine }
    property var engine
    property string query: ""
    readonly property var web: engine ? engine.webapps : null
    readonly property var mine: engine && engine.revision >= 0 && web ? web.instances.filter(m => matches(m)) : []
    property string selected: ""
    property string confirm: ""        // "<action>:<id>" waiting for a second click
    property string renaming: ""
    onSelectedChanged: { confirm = ""; renaming = "" }
    spacing: 0

    function matches(m) { return query === "" || (m.name + " " + m.host).toLowerCase().indexOf(query.toLowerCase()) >= 0 }

    TaosText {
        Layout.topMargin: 6; Layout.bottomMargin: 6
        text: qsTr("Yours"); font.pixelSize: Look.title; font.weight: Font.DemiBold
        Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
    }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: instCol.implicitHeight
        radius: Look.radiusAsk - Look.space1; color: Look.surface; clip: true
        ColumnLayout {
            id: instCol
            width: parent.width
            spacing: 0
            Repeater {
                model: mineStable.value
                delegate: ColumnLayout {
                    id: inst
                    required property var modelData
                    required property int index
                    readonly property bool open: root.selected === modelData.id
                    readonly property bool busy: root.engine.revision >= 0 && root.web.isBusy(modelData.id)
                    Layout.fillWidth: true
                    spacing: 0
                    C.ItemDelegate {
                        Layout.fillWidth: true
                        implicitHeight: 60
                        hoverEnabled: true
                        objectName: "instance-" + inst.modelData.id
                        Accessible.role: Accessible.ListItem
                        Accessible.name: inst.modelData.name + ", " + inst.modelData.host + ", " + inst.modelData.sizeText + ", " + inst.modelData.lastUsedText
                        onClicked: root.selected = inst.open ? "" : inst.modelData.id
                        background: Rectangle {
                            color: parent.down ? Look.pressed : parent.hovered || parent.visualFocus ? Look.hover : "transparent"
                            Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 64 } height: 1; color: Look.hairline
                                        visible: inst.index < root.mine.length - 1 || inst.open }
                        }
                        contentItem: RowLayout {
                            spacing: 12
                            AppTile { Layout.leftMargin: 12; size: 40; plate: true; letter: inst.modelData.letter; iconUrl: inst.modelData.iconUrl; name: inst.modelData.name ? inst.modelData.name : "" }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 1
                                TaosText { text: inst.modelData.name; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                                TaosText { text: inst.modelData.host + "  ·  " + inst.modelData.sizeText + "  ·  " + inst.modelData.lastUsedText
                                           color: Look.textSecondary; font.pixelSize: Look.small; elide: Text.ElideRight; Layout.fillWidth: true
                                           font.features: { "tnum": 1 } }
                            }
                            Chip { visible: inst.modelData.running; text: qsTr("Open"); tone: "success"; accessibleName: qsTr("Window is open") }
                            TaosText { visible: inst.busy; text: root.web.busyText(inst.modelData.id); color: Look.textSecondary; font.pixelSize: Look.small }
                            TaosButton {
                                text: qsTr("Open"); variant: "primary"; compact: true; Layout.rightMargin: 12
                                enabled: !inst.busy
                                accessibleName: qsTr("Open %1").arg(inst.modelData.name)
                                onClicked: root.web.launch(inst.modelData.id)
                            }
                        }
                    }
                    Item {
                        visible: inst.open
                        Layout.fillWidth: true
                        implicitHeight: visible ? strip.implicitHeight + 16 : 0
                        ColumnLayout {
                            id: strip
                            anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 64; rightMargin: 16; topMargin: 4 }
                            spacing: 10
                            TaosText {
                                Layout.fillWidth: true; wrapMode: Text.Wrap
                                text: qsTr("%1 on disk. Window id %2.").arg(inst.modelData.sizeText).arg(inst.modelData.app_id)
                                color: Look.textSecondary; font.pixelSize: Look.small
                            }
                            RowLayout {
                                visible: root.renaming === inst.modelData.id
                                spacing: 8
                                TaosField { id: renameField; objectName: "renameField"; Layout.preferredWidth: 220; text: inst.modelData.name
                                            accessibleName: qsTr("New name"); onAccepted: renameGo.clicked()
                                            onVisibleChanged: if (visible) { forceActiveFocus(); selectAll() } }
                                TaosButton { id: renameGo; objectName: "renameSave"; text: qsTr("Save"); variant: "primary"; compact: true
                                             onClicked: { root.web.rename(inst.modelData.id, renameField.text); root.renaming = "" } }
                                TaosButton { text: qsTr("Cancel"); variant: "ghost"; compact: true; onClicked: root.renaming = "" }
                            }
                            Flow {
                                Layout.fillWidth: true
                                Layout.topMargin: root.renaming === inst.modelData.id && Look.phoneRoom(Window.width) ? 6 : 0
                                spacing: 8
                                visible: root.confirm === "" || root.confirm.split(":")[1] !== inst.modelData.id
                                TaosButton { objectName: "renameButton"; text: qsTr("Rename"); compact: true; enabled: !inst.busy
                                             onClicked: root.renaming = inst.modelData.id }
                                TaosButton { objectName: "cloneButton"; text: qsTr("Clone"); compact: true; enabled: !inst.busy
                                             accessibleName: qsTr("Clone %1, copying its sign-in").arg(inst.modelData.name)
                                             onClicked: root.web.clone(inst.modelData.id) }
                                TaosButton { objectName: "clearButton"; text: qsTr("Clear data"); compact: true; enabled: !inst.busy
                                             onClicked: root.confirm = "clear:" + inst.modelData.id }
                                TaosButton { objectName: "removeButton"; text: qsTr("Remove"); variant: "danger"; compact: true; enabled: !inst.busy
                                             onClicked: root.confirm = "remove:" + inst.modelData.id }
                            }
                            RowLayout {
                                visible: root.confirm !== "" && root.confirm.split(":")[1] === inst.modelData.id
                                spacing: 8
                                TaosText {
                                    Layout.fillWidth: true; wrapMode: Text.Wrap
                                    text: root.confirm.indexOf("clear:") === 0
                                          ? qsTr("Sign out and delete everything this web app stored? Its window must be closed.")
                                          : qsTr("Remove this web app and delete its sign-in and data? Its window must be closed.")
                                    font.pixelSize: Look.small
                                }
                                TaosButton {
                                    objectName: "confirmButton"
                                    text: root.confirm.indexOf("clear:") === 0 ? qsTr("Clear data") : qsTr("Remove"); variant: "danger"; compact: true
                                    onClicked: {
                                        if (root.confirm.indexOf("clear:") === 0) root.web.clearData(inst.modelData.id)
                                        else { root.web.remove(inst.modelData.id); root.selected = "" }
                                        root.confirm = ""
                                    }
                                }
                                TaosButton { text: qsTr("Keep"); variant: "ghost"; compact: true; onClicked: root.confirm = "" }
                            }
                        }
                    }
                }
            }
        }
    }
}
