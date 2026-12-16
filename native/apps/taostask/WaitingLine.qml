// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Waiting line under a GpuLane (not drawn at all when empty).
ColumnLayout {
    id: root
    property var waiting: []
    property bool actionsEnabled: true
    property bool phone: false
    property string errorJobId: ""
    property string errorText: ""

    signal openJob(string jobId)
    signal bumpRequested(string jobId)
    signal cancelRequested(string jobId)
    signal openAllPriorities()
    signal openWaitingSheet()

    visible: waiting && waiting.length > 0
    spacing: Look.space2

    // Phone compact waiting trigger strip (opens bottom sheet)
    Rectangle {
        visible: root.phone && root.waiting && root.waiting.length > 0
        Layout.fillWidth: true
        implicitHeight: 48
        radius: Look.radiusControl
        color: Look.field
        border.width: 1
        border.color: Look.hairline

        MouseArea {
            anchors.fill: parent
            onClicked: root.openWaitingSheet()
        }
        RowLayout {
            anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space3 }
            spacing: Look.space2
            Glyph { name: "rows"; size: 15; color: Look.textSecondary }
            TaosText {
                Layout.fillWidth: true
                text: qsTr("%n waiting", "", root.waiting ? root.waiting.length : 0)
                font.pixelSize: Look.bodyMedium
                font.weight: Font.Medium
                color: Look.text
                tabular: true
            }
            Glyph { name: "chevron-right"; size: 15; color: Look.textSecondary }
        }
    }

    // Desktop waiting list
    ColumnLayout {
        visible: !root.phone && root.waiting && root.waiting.length > 0
        Layout.fillWidth: true
        spacing: Look.space2

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            TaosText {
                text: qsTr("Waiting")
                font.pixelSize: Look.body
                font.weight: Font.DemiBold
                color: Look.textSecondary
            }
            Chip {
                text: String(root.waiting ? root.waiting.length : 0)
                tone: "neutral"
            }
            Item { Layout.fillWidth: true }
            TaosButton {
                visible: root.waiting && root.waiting.length > 4
                variant: "ghost"
                compact: true
                text: qsTr("+%1 more in Priorities").arg(root.waiting.length - 4)
                onClicked: root.openAllPriorities()
            }
        }

        Repeater {
            model: root.waiting ? root.waiting.slice(0, 4) : []
            delegate: JobToken {
                required property var modelData
                required property int index
                Layout.fillWidth: true
                job: modelData
                isFirstInLine: index === 0
                actionsEnabled: root.actionsEnabled
                phone: root.phone
                inlineError: (root.errorJobId === modelData.id) ? root.errorText : ""
                onOpenJob: function(id) { root.openJob(id) }
                onBumpRequested: function(id) { root.bumpRequested(id) }
                onCancelRequested: function(id) { root.cancelRequested(id) }
            }
        }
    }
}
