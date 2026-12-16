// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Hero card for one graphics card: header + memory meter + resident + active task + waiting line.
FocusScope {
    id: root
    property var lane: ({})
    property bool actionsEnabled: true
    property bool phone: false
    property string errorJobId: ""
    property string errorText: ""

    signal openJob(string jobId)
    signal bumpRequested(string jobId)
    signal cancelRequested(string jobId)
    signal openAllPriorities()
    signal openWaitingSheet(var laneData)

    readonly property bool connected: lane.connected !== false
    readonly property bool hasActive: lane.hasActive === true
    readonly property bool hasProblem: lane.hasProblem === true
    readonly property bool stackBody: root.phone || width < 680

    implicitHeight: card.implicitHeight
    implicitWidth: 640
    activeFocusOnTab: true
    opacity: connected ? 1.0 : 0.58

    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("%1. %2. %3. %4 waiting.")
        .arg(lane.shortName || lane.name || "")
        .arg(lane.memoryLine || "")
        .arg(lane.laneSentence || "")
        .arg(lane.waitingCount || 0)

    GlassPanel {
        id: card
        anchors { left: parent.left; right: parent.right }
        implicitHeight: bodyCol.implicitHeight + Look.space4 * 2
        radius: Look.radiusCard

        // Focus ring when lane itself is focused
        Rectangle {
            anchors.fill: parent
            radius: card.radius
            color: "transparent"
            border.width: root.activeFocus ? 2 : 0
            border.color: Look.focusRing
        }

        // Left status accent rule (3 px: accent while active, danger on problem, subtle when idle)
        Rectangle {
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 1 }
            width: 3
            radius: 2
            color: root.hasProblem ? Look.danger : (root.hasActive ? Look.accent : "transparent")
            Behavior on color { ColorAnimation { duration: Look.base } }
        }

        ColumnLayout {
            id: bodyCol
            anchors { fill: parent; margins: Look.space4; leftMargin: Look.space4 + 4 }
            spacing: Look.space3

            // Header row: card short name, chips, and tabular memory summary
            RowLayout {
                Layout.fillWidth: true
                spacing: Look.space2

                TaosText {
                    text: root.lane.shortName || root.lane.name || ""
                    font.pixelSize: Look.heading
                    font.weight: Font.DemiBold
                    color: Look.text
                    elide: Text.ElideRight
                }

                Chip {
                    visible: !root.connected
                    text: qsTr("Not connected")
                    glyph: "alert"
                    tone: "warning"
                }

                Chip {
                    visible: root.connected && root.lane.temperatureC !== undefined && root.lane.temperatureC >= 0
                    text: (root.lane.temperatureC || 0) + " \u00b0C"
                    tone: root.lane.tempTone || "neutral"
                }

                TaosText {
                    visible: !root.phone && root.connected && root.lane.powerW !== undefined && root.lane.powerW >= 0
                    text: (root.lane.powerW || 0) + " W"
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    tabular: true
                }

                Item { Layout.fillWidth: true }

                TaosText {
                    text: root.connected ? (root.lane.memoryLine || "") : qsTr("This card is not connected right now.")
                    font.pixelSize: root.phone ? Look.body : Look.bodyMedium
                    color: Look.textSecondary
                    tabular: true
                    elide: Text.ElideRight
                }
            }

            // Segmented VRAM bar
            VramMeter {
                Layout.fillWidth: true
                totalMb: root.lane.totalMb || 0
                residentMb: root.lane.residentMb || 0
                taskMb: root.lane.taskMb || 0
                reservedMb: root.lane.reservedMb || 0
                otherMb: root.lane.otherMb || 0
                known: root.connected && (root.lane.memoryKnown !== false)
            }

            // Disconnected notice or Resident + Active Task pair
            GridLayout {
                visible: root.connected
                Layout.fillWidth: true
                columns: root.stackBody ? 1 : 2
                columnSpacing: Look.space3
                rowSpacing: Look.space3

                ResidentTile {
                    Layout.fillWidth: true
                    Layout.fillHeight: !root.stackBody
                    Layout.preferredWidth: root.stackBody ? -1 : 260
                    Layout.alignment: Qt.AlignTop
                    residents: root.lane.residents || []
                    memoryBreakdown: root.lane.memoryBreakdown || []
                    phone: root.phone
                }

                JobCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: !root.stackBody
                    Layout.preferredWidth: root.stackBody ? -1 : 460
                    Layout.alignment: Qt.AlignTop
                    hasActive: root.hasActive
                    job: root.lane.activeJob || ({})
                    phone: root.phone
                    onOpenJob: function(id) { root.openJob(id) }
                }
            }

            // Waiting line (only drawn when waiting.length > 0)
            WaitingLine {
                Layout.fillWidth: true
                waiting: root.lane.waiting || []
                actionsEnabled: root.actionsEnabled && root.connected
                phone: root.phone
                errorJobId: root.errorJobId
                errorText: root.errorText
                onOpenJob: function(id) { root.openJob(id) }
                onBumpRequested: function(id) { root.bumpRequested(id) }
                onCancelRequested: function(id) { root.cancelRequested(id) }
                onOpenAllPriorities: root.openAllPriorities()
                onOpenWaitingSheet: root.openWaitingSheet(root.lane)
            }
        }
    }
}
