// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

Rectangle {
    id: root
    required property var engine
    property bool narrow: false

    objectName: "archivedProjectsPanel"
    radius: Look.radiusCard
    color: Look.card
    border.width: 1
    border.color: Look.hairline
    implicitHeight: col.implicitHeight + 2 * Look.space5

    ColumnLayout {
        id: col
        anchors.fill: parent
        anchors.margins: Look.space5
        spacing: Look.space3

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            TaosText {
                text: qsTr("Archived projects")
                font.pixelSize: Look.cardTitle
                font.weight: Font.DemiBold
                color: Look.text
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "refreshArchivedButton"
                text: qsTr("Refresh")
                implicitHeight: Look.minHit
                enabled: !root.engine.archivedBusy
                onClicked: root.engine.loadArchived()
                Accessible.name: text
            }
        }

        TaosText {
            Layout.fillWidth: true
            visible: root.engine.archivedState === "loading"
            text: qsTr("Loading archived projects...")
            color: Look.textSecondary
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: root.engine.archivedState === "error"
            spacing: Look.space2
            TaosText {
                Layout.fillWidth: true
                text: root.engine.archivedError
                color: Look.danger
                wrapMode: Text.WordWrap
            }
            TaosButton {
                objectName: "archivedRetryButton"
                text: qsTr("Try again")
                implicitHeight: Look.minHit
                onClicked: root.engine.loadArchived()
            }
        }

        EmptyState {
            Layout.fillWidth: true
            visible: root.engine.archivedState === "ready" && root.engine.archivedProjects.length === 0
            glyph: "rows"
            title: qsTr("No archived projects")
            detail: qsTr("Archived projects appear here so you can bring them back.")
        }

        Repeater {
            model: root.engine.archivedProjects
            delegate: Rectangle {
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: row.implicitHeight + 2 * Look.space3
                radius: Look.radius10
                color: Look.surface
                border.width: 1
                border.color: Look.hairline
                objectName: "archived-" + (modelData.id || "")

                RowLayout {
                    id: row
                    anchors.fill: parent
                    anchors.margins: Look.space3
                    spacing: Look.space3

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        TaosText {
                            Layout.fillWidth: true
                            text: modelData.name || qsTr("Unnamed project")
                            font.pixelSize: Look.body
                            font.weight: Font.DemiBold
                            color: Look.text
                            elide: Text.ElideRight
                        }
                        TaosText {
                            Layout.fillWidth: true
                            text: modelData.slug || ""
                            font.pixelSize: Look.small
                            color: Look.textSecondary
                            elide: Text.ElideRight
                            visible: (modelData.slug || "") !== ""
                        }
                    }

                    TaosButton {
                        objectName: "unarchive-" + (modelData.id || "")
                        text: qsTr("Bring back")
                        implicitHeight: Look.minHit
                        enabled: !root.engine.archivedBusy
                        onClicked: root.engine.unarchiveProject(modelData.id)
                        Accessible.name: qsTr("Bring back %1").arg(modelData.name || qsTr("project"))
                    }
                }
            }
        }
    }
}
