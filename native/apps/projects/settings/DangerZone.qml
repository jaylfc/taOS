// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

Rectangle {
    id: root
    required property var engine
    required property string projectId
    required property string projectName   // the saved name, not what is being typed
    required property bool busy
    property bool narrow: false
    property bool confirmArchive: false
    property bool confirmDelete: false

    objectName: "dangerZone"
    radius: Look.radiusCard
    color: Look.card
    border.width: 1
    border.color: Look.hairline
    implicitHeight: col.implicitHeight + 2 * Look.space5

    // a question asked about one project never waits on the next one
    onProjectIdChanged: { confirmArchive = false; resetDelete() }

    function resetDelete() {
        confirmDelete = false
        deleteField.text = ""
    }

    ColumnLayout {
        id: col
        anchors.fill: parent
        anchors.margins: Look.space5
        spacing: Look.space4

        TaosText {
            text: qsTr("Danger zone")
            font.pixelSize: Look.cardTitle
            font.weight: Font.DemiBold
            color: Look.text
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }

        TaosText {
            Layout.fillWidth: true
            text: qsTr("Archive hides this project from the active list. You can bring it back later.")
            color: Look.textSecondary
            wrapMode: Text.WordWrap
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            TaosButton {
                objectName: "archiveProjectButton"
                text: qsTr("Archive project")
                enabled: !root.busy
                implicitHeight: Look.minHit
                onClicked: {
                    root.confirmDelete = false
                    root.confirmArchive = !root.confirmArchive
                }
                Accessible.name: text
            }
            Item { Layout.fillWidth: true }
        }

        TaosText {
            objectName: "archiveQuestion"
            Layout.fillWidth: true
            visible: root.confirmArchive
            text: qsTr("Archive %1?").arg(root.projectName)
            color: Look.text
            font.pixelSize: Look.body
            wrapMode: Text.WordWrap
            Accessible.ignored: false
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            visible: root.confirmArchive
            TaosButton {
                objectName: "confirmArchiveProjectButton"
                text: qsTr("Archive this project")
                variant: "primary"
                enabled: !root.busy
                implicitHeight: Look.minHit
                onClicked: {
                    root.confirmArchive = false
                    root.engine.archiveProject()
                }
                Accessible.name: text
            }
            TaosButton {
                objectName: "cancelArchiveProjectButton"
                text: qsTr("Cancel")
                enabled: !root.busy
                implicitHeight: Look.minHit
                onClicked: root.confirmArchive = false
                Accessible.name: text
            }
            Item { Layout.fillWidth: true }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 1
            color: Look.hairline
        }

        TaosText {
            Layout.fillWidth: true
            text: qsTr("Deleting marks the project as deleted, archives its chat channels, and renames its folder on the controller. It does not erase data. This cannot be undone from the app.")
            color: Look.textSecondary
            wrapMode: Text.WordWrap
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            TaosButton {
                objectName: "deleteProjectButton"
                text: qsTr("Delete project")
                variant: "danger"
                enabled: !root.busy
                implicitHeight: Look.minHit
                onClicked: {
                    root.confirmArchive = false
                    root.confirmDelete = !root.confirmDelete
                    if (!root.confirmDelete)
                        root.resetDelete()
                }
                Accessible.name: text
            }
            Item { Layout.fillWidth: true }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            visible: root.confirmDelete

            TaosText {
                Layout.fillWidth: true
                text: qsTr("Type %1 to confirm deletion.").arg(root.projectName)
                color: Look.text
                wrapMode: Text.WordWrap
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }

            TaosField {
                id: deleteField
                objectName: "deleteConfirmField"
                Layout.fillWidth: true
                implicitHeight: Look.minHit
                placeholderText: root.projectName
                accessibleName: qsTr("Type project name to confirm delete")
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Look.space3
                TaosButton {
                    id: confirmDeleteButton
                    objectName: "confirmDeleteProjectButton"
                    text: qsTr("Delete this project")
                    variant: "danger"
                    enabled: !root.busy && deleteField.text === root.projectName
                    implicitHeight: Look.minHit
                    onClicked: root.engine.deleteProject(deleteField.text)
                    Accessible.name: text
                }
                TaosButton {
                    objectName: "cancelDeleteProjectButton"
                    text: qsTr("Cancel")
                    enabled: !root.busy
                    implicitHeight: Look.minHit
                    onClicked: root.resetDelete()
                    Accessible.name: text
                }
                Item { Layout.fillWidth: true }
            }
        }
    }
}
