// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Active task area inside a GpuLane (or calm idle copy when nothing is running).
Rectangle {
    id: root
    property bool hasActive: false
    property var job: ({})
    property bool phone: false

    signal openJob(string jobId)

    implicitHeight: col.implicitHeight + Look.space3 * 2
    implicitWidth: 340
    radius: Look.radiusControl
    color: Look.raised
    border.width: 1
    border.color: hoverArea.containsMouse && root.hasActive ? Look.accent : Look.hairline
    Behavior on border.color { ColorAnimation { duration: Look.fast } }

    MouseArea {
        id: hoverArea
        anchors.fill: parent
        hoverEnabled: true
        enabled: root.hasActive && (root.job.id || "") !== ""
        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: root.openJob(root.job.id)
    }

    ColumnLayout {
        id: col
        anchors { fill: parent; margins: Look.space3 }
        spacing: Look.space2

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            TaosText {
                text: qsTr("Doing now")
                font.pixelSize: Look.body
                font.weight: Font.DemiBold
                color: Look.textSecondary
            }
            Item { Layout.fillWidth: true }
            Chip {
                visible: root.hasActive && (root.job.hasBand === true)
                text: root.job.bandLabel || ""
                glyph: root.job.bandGlyph || ""
                tone: root.job.band === 0 ? "accent" : "neutral"
            }
        }

        // Idle state
        TaosText {
            visible: !root.hasActive
            Layout.fillWidth: true
            text: qsTr("Nothing running. Ready for work.")
            font.pixelSize: root.phone ? Look.bodyMedium : Look.body
            color: Look.textSecondary
            wrapMode: Text.Wrap
        }

        // Active job details + horizontal step timeline
        ColumnLayout {
            visible: root.hasActive
            Layout.fillWidth: true
            spacing: Look.space3

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                TaosText {
                    Layout.fillWidth: true
                    text: root.job.title || ""
                    font.pixelSize: Look.cardTitle
                    font.weight: Font.DemiBold
                    color: Look.text
                    elide: Text.ElideRight
                }
                TaosText {
                    Layout.fillWidth: true
                    text: (root.job.requester || "")
                          + ((root.job.model || "") !== "" ? " \u00b7 " + root.job.model : "")
                          + ((root.job.size || "") !== "" ? " \u00b7 " + root.job.size : "")
                    font.pixelSize: root.phone ? Look.body : Look.small
                    color: Look.textSecondary
                    elide: Text.ElideRight
                }
            }

            // Active sentence + progress bar
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Look.space1

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Look.space2
                    TaosText {
                        Layout.fillWidth: true
                        text: root.job.activeSentence || ""
                        font.pixelSize: Look.bodyMedium
                        font.weight: Font.Medium
                        color: Look.text
                        elide: Text.ElideRight
                    }
                    TaosText {
                        visible: (root.job.activeEstimate || "") !== ""
                        text: root.job.activeEstimate || ""
                        font.pixelSize: root.phone ? Look.body : Look.small
                        color: Look.textSecondary
                        tabular: true
                    }
                    TaosText {
                        visible: (root.job.activeElapsedText || "") !== ""
                        text: root.job.activeElapsedText || ""
                        font.pixelSize: root.phone ? Look.body : Look.small
                        font.weight: Font.Medium
                        color: Look.accent
                        tabular: true
                    }
                }

                ProgressTrack {
                    Layout.fillWidth: true
                    indeterminate: (root.job.activeProgress === undefined || root.job.activeProgress < 0)
                    value: (root.job.activeProgress !== undefined && root.job.activeProgress >= 0) ? root.job.activeProgress : 0
                    tone: "accent"
                }
            }

            // Horizontal steps (desktop) or compact step progress on phone
            StepTimeline {
                visible: !root.phone && Boolean(root.job && root.job.steps && root.job.steps.length > 0)
                Layout.fillWidth: true
                steps: root.job.steps || []
                orientation: "horizontal"
                phone: root.phone
            }
        }

        Item { Layout.fillHeight: true }
    }
}
