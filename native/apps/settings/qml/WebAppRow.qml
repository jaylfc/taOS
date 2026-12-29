// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0
import Taos.Style 1.0

// One web app instance in Settings > Apps: name, site, storage used, last used; Open, and Rename, Clone, Clear data
// and Remove behind the row (a second click confirms what deletes). `overview` is the AppsOverview.
Item {
    id: row
    property var overview
    property var inst: ({})
    property bool open: false
    property string confirm: ""
    property bool renaming: false
    readonly property bool busy: overview && overview.revision >= 0 ? overview.webapps().isBusy(inst.id) : false
    width: parent ? parent.width : 400
    implicitHeight: head.height + (open ? strip.implicitHeight + 14 : 0)
    height: implicitHeight
    clip: true
    objectName: "webapp-" + inst.id

    Rectangle { x: 18; width: parent.width - 36; height: 1; color: Look.hairline; visible: row.y > 0 }
    Rectangle {
        id: head
        width: parent.width
        height: Math.max(60, line.implicitHeight + 16)
        radius: Look.radiusRow
        color: hover.hovered || fs.activeFocus ? Look.selection : "transparent"
        FocusScope {
            id: fs
            anchors.fill: parent
            activeFocusOnTab: true
            Keys.onReturnPressed: row.open = !row.open
            Keys.onSpacePressed: row.open = !row.open
            Accessible.role: Accessible.ListItem
            Accessible.name: inst.name + ", " + inst.host + ", " + inst.sizeText + ", " + inst.lastUsedText
            Accessible.onPressAction: row.open = !row.open
        }
        HoverHandler { id: hover }
        TapHandler { onTapped: { fs.forceActiveFocus(); row.open = !row.open } }
        RowLayout {
            id: line
            x: 18; width: parent.width - 36
            anchors.verticalCenter: parent.verticalCenter
            spacing: 14
            Rectangle {
                Layout.preferredWidth: 36; Layout.preferredHeight: 36; radius: Look.radius10; color: Look.control
                Image {
                    anchors.fill: parent; anchors.margins: 4
                    source: inst.iconUrl ? inst.iconUrl : ""
                    sourceSize: Qt.size(64, 64); fillMode: Image.PreserveAspectFit
                    visible: status === Image.Ready; asynchronous: true
                }
                TaosText { anchors.centerIn: parent; text: inst.letter ? inst.letter : "?"; color: Look.textSecondary
                           font.weight: Font.DemiBold; visible: !inst.iconUrl }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 1
                TaosText { Layout.fillWidth: true; text: inst.name; font.weight: Font.DemiBold; elide: Text.ElideRight }
                TaosText { Layout.fillWidth: true; text: inst.host + "  ·  " + inst.sizeText + "  ·  " + inst.lastUsedText
                           font.pixelSize: Look.line; color: Look.textSecondary; elide: Text.ElideRight }
            }
            TaosText { visible: inst.running === true; text: qsTr("Open now"); font.pixelSize: Look.small; color: Look.success }
            TaosText { visible: row.busy; text: row.overview ? row.overview.webapps().busyText(inst.id) : ""; font.pixelSize: Look.small
                       color: Look.textSecondary }
            PillButton { objectName: "openButton"; big: true; text: qsTr("Open"); variant: "primary"; enabled: !row.busy
                         accessibleName: qsTr("Open %1").arg(inst.name); onClicked: row.overview.webapps().launch(inst.id) }
        }
    }
    ColumnLayout {
        id: strip
        visible: row.open
        anchors { left: parent.left; right: parent.right; top: head.bottom; leftMargin: 68; rightMargin: 18; topMargin: 2 }
        spacing: 8
        BodyText { Layout.fillWidth: true; text: qsTr("Window id %1. Its own storage and sign-in; nothing is shared with other web apps.").arg(inst.app_id)
                   font.pixelSize: Look.small; color: Look.textSecondary }
        RowLayout {
            visible: row.renaming
            spacing: 8
            Rectangle {
                Layout.preferredWidth: 220; Layout.preferredHeight: 36; radius: height / 2; color: Look.control
                border.width: nameInput.activeFocus ? 2 : 0
                border.color: Look.focusRing
                TextInput {
                    id: nameInput
                    objectName: "renameInput"
                    TouchTarget {}
                    anchors { fill: parent; leftMargin: 14; rightMargin: 14 }
                    verticalAlignment: TextInput.AlignVCenter
                    color: Look.text; font.family: Look.family; font.pixelSize: Look.body; selectByMouse: true
                    clip: true
                    text: inst.name
                    Accessible.name: qsTr("New name"); Accessible.role: Accessible.EditableText
                    onVisibleChanged: if (visible) { forceActiveFocus(); selectAll() }
                    onAccepted: save.clicked()
                }
            }
            PillButton { id: save; objectName: "renameSave"; big: true; text: qsTr("Save"); variant: "primary"
                         onClicked: { row.overview.webapps().rename(inst.id, nameInput.text); row.renaming = false } }
            PillButton { big: true; text: qsTr("Cancel"); onClicked: row.renaming = false }
        }
        Flow {
            Layout.fillWidth: true; spacing: 8
            visible: row.confirm === "" && !row.renaming
            PillButton { objectName: "renameButton"; big: true; text: qsTr("Rename"); enabled: !row.busy; onClicked: row.renaming = true }
            PillButton { objectName: "cloneButton"; big: true; text: qsTr("Clone"); enabled: !row.busy
                         accessibleName: qsTr("Clone %1, copying its sign-in").arg(inst.name); onClicked: row.overview.webapps().clone(inst.id) }
            PillButton { objectName: "clearButton"; big: true; text: qsTr("Clear data"); enabled: !row.busy; onClicked: row.confirm = "clear" }
            PillButton { objectName: "removeButton"; big: true; text: qsTr("Remove"); danger: true; enabled: !row.busy; onClicked: row.confirm = "remove" }
        }
        RowLayout {
            visible: row.confirm !== ""
            spacing: 8
            BodyText { Layout.fillWidth: true; font.pixelSize: Look.line
                       text: row.confirm === "clear" ? qsTr("Sign out and delete everything this web app stored? Its window must be closed.")
                                                     : qsTr("Remove this web app and delete its sign-in and data? Its window must be closed.") }
            PillButton { objectName: "confirmButton"; big: true; text: row.confirm === "clear" ? qsTr("Clear data") : qsTr("Remove"); danger: true
                         onClicked: { if (row.confirm === "clear") row.overview.webapps().clearData(inst.id); else row.overview.webapps().remove(inst.id); row.confirm = "" } }
            PillButton { big: true; text: qsTr("Keep"); onClicked: row.confirm = "" }
        }
    }
}
