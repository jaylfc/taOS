// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A phone's list of projects: a bottom sheet, opened from the project's name in the top bar.
C.Popup {
    id: root
    required property var engine
    /// A project was picked (the sheet has closed).
    signal chosen(string id)
    signal newProjectRequested()
    objectName: "projectSheet"
    modal: true; dim: true; focus: true
    width: parent ? parent.width : 390
    x: 0; y: parent ? parent.height - height : 0
    padding: 12
    height: Math.min(parent ? parent.height * 0.7 : 500, listProjects.contentHeight + 94)
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle { radius: 16; color: Look.ground; border.width: 1; border.color: Look.hairline }
    contentItem: ColumnLayout {
        spacing: 6
        RowLayout {
            Layout.fillWidth: true
            TaosText { text: qsTr("Projects"); font.pixelSize: Look.title; font.weight: Font.DemiBold; Layout.margins: 4; Layout.fillWidth: true }
            TaosButton {
                objectName: "phoneNewProject"
                implicitHeight: Look.minHit
                glyph: "plus"
                text: qsTr("New project")
                onClicked: { root.close(); root.newProjectRequested() }
            }
        }
        ListView {
            id: listProjects
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true
            model: root.engine.projects
            delegate: C.ItemDelegate {
                id: pr
                required property string projectId
                required property string name
                required property int ready
                required property int progress
                width: ListView.view.width
                implicitHeight: 52
                Accessible.role: Accessible.RadioButton
                Accessible.name: name
                Accessible.checked: root.engine.selectedProjectId === projectId
                onClicked: { root.close(); root.chosen(projectId) }
                background: Rectangle { radius: 10; color: root.engine.selectedProjectId === pr.projectId ? Look.selection : pr.down ? Look.pressed : "transparent" }
                contentItem: RowLayout {
                    spacing: 10
                    Glyph { name: "columns"; size: 18; stroke: 1.8; color: Look.textSecondary }
                    TaosText { text: pr.name; Layout.fillWidth: true; font.pixelSize: Look.bodyMedium; elide: Text.ElideRight }
                    TaosText { visible: pr.ready >= 0; text: pr.ready + (pr.progress > 0 ? " · " + pr.progress : ""); color: Look.textTertiary }
                }
            }
        }
    }
}
