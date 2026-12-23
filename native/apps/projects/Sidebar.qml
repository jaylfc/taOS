// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The projects: "My work" first, then every project with its open and in-progress counts. On a narrow window it
// folds to icons.
Item {
    id: root
    required property var engine
    property bool compact: false
    signal chosen()
    signal newProjectRequested()
    objectName: "sidebar"

    Rectangle { anchors.fill: parent; color: Look.surface }
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Look.hairline }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 14
            Layout.bottomMargin: 8
            visible: !root.compact
            TaosText {
                text: qsTr("Projects")
                font.pixelSize: Look.title
                font.weight: Font.DemiBold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Item { Layout.fillWidth: true }
        }
        Item { visible: root.compact; Layout.preferredHeight: 14 }

        C.ScrollView {
            C.ScrollBar.vertical.interactive: Look.isCompact(Window.width) ? false : undefined
            C.ScrollBar.horizontal.interactive: Look.isCompact(Window.width) ? false : undefined
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: parent.width
                spacing: 2
                Loader {
                    Layout.fillWidth: true
                    Layout.leftMargin: 8
                    Layout.rightMargin: 8
                    sourceComponent: root.compact ? iconRow : fullRow
                    property string pid: "__mine__"
                    property string label: qsTr("My work")
                    property string glyphName: "user"
                    property string countText: ""
                }
                Rectangle { Layout.fillWidth: true; Layout.margins: 10; implicitHeight: 1; color: Look.hairline }
                Repeater {
                    model: root.engine.projects
                    delegate: Loader {
                        required property string projectId
                        required property string name
                        required property int ready
                        required property int progress
                        Layout.fillWidth: true
                        Layout.leftMargin: 8
                        Layout.rightMargin: 8
                        sourceComponent: root.compact ? iconRow : fullRow
                        property string pid: projectId
                        property string label: name
                        property string glyphName: "columns"
                        property string countText: ready >= 0 ? ready + (progress > 0 ? " · " + progress : "") : ""
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Look.hairline }
        TaosButton {
            objectName: "newProjectButton"
            Layout.fillWidth: true
            Layout.margins: Look.space2
            implicitHeight: 36
            variant: "ghost"
            glyph: "plus"
            text: root.compact ? "" : qsTr("New project")
            accessibleName: qsTr("New project")
            onClicked: root.newProjectRequested()
            C.ToolTip.visible: root.compact && hovered; C.ToolTip.text: qsTr("New project"); C.ToolTip.delay: 400
        }
    }

    Component {
        id: fullRow
        SidebarItem {
            text: label
            glyph: glyphName
            count: countText
            current: root.engine.selectedProjectId === pid
            objectName: "project-" + pid
            onClicked: { root.engine.selectProject(pid); root.chosen() }
        }
    }
    Component {
        id: iconRow
        C.AbstractButton {
            id: ib
            implicitHeight: 40
            hoverEnabled: true
            focusPolicy: Qt.StrongFocus
            Accessible.role: Accessible.RadioButton
            Accessible.name: label
            Accessible.checked: root.engine.selectedProjectId === pid
            objectName: "project-" + pid
            onClicked: { root.engine.selectProject(pid); root.chosen() }
            background: Rectangle {
                radius: Look.radiusControl
                color: root.engine.selectedProjectId === pid ? Look.selection : ib.hovered ? Look.hover : "transparent"
                border.width: ib.visualFocus ? 2 : 0; border.color: Look.focusRing
            }
            contentItem: Glyph { anchors.centerIn: parent; name: glyphName; size: 18; stroke: 1.8
                                 color: root.engine.selectedProjectId === pid ? Look.text : Look.textSecondary }
            C.ToolTip.visible: hovered; C.ToolTip.text: label; C.ToolTip.delay: 400
        }
    }
}
