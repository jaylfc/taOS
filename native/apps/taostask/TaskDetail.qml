// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Right-hand (or full-screen on phone) task detail Inspector with full vertical StepTimeline,
// plain failure reason + action, collapsed Technical details disclosure, and task actions.
Inspector {
    id: root
    required property var engine
    property string jobId: ""

    signal openPlacement()

    readonly property var job: jobId !== "" ? engine.jobById(jobId) : ({})
    property bool showTechnical: false
    property bool confirmingCancel: false

    onJobIdChanged: {
        showTechnical = false
        confirmingCancel = false
    }

    eyebrow: (job.cardName || "") !== "" ? job.cardName : qsTr("Task")
    title: job.title || ""

    ColumnLayout {
        Layout.fillWidth: true
        Layout.leftMargin: Look.space4
        Layout.rightMargin: Look.space4
        Layout.bottomMargin: Look.space5
        spacing: Look.space4

        TaosText {
            Layout.fillWidth: true
            text: job.title || ""
            font.pixelSize: Look.heading
            font.weight: Font.DemiBold
            color: Look.text
            wrapMode: Text.Wrap
        }

        // Status + Band + Requester metadata
        Flow {
            Layout.fillWidth: true
            spacing: Look.space2

            Chip {
                text: (job.status === "running" || job.status === "starting") ? qsTr("Running")
                    : (job.status === "queued" || job.status === "blocked") ? qsTr("Waiting")
                    : job.status === "done" ? qsTr("Done")
                    : job.status === "failed" ? qsTr("Problem")
                    : qsTr("Cancelled")
                tone: (job.status === "running" || job.status === "starting") ? "accent"
                    : job.status === "done" ? "success"
                    : job.status === "failed" ? "danger"
                    : "neutral"
            }
            Chip {
                visible: job.hasBand === true
                text: job.bandLabel || ""
                glyph: job.bandGlyph || ""
                tone: job.band === 0 ? "accent" : "neutral"
            }
            Chip {
                visible: (job.model || "") !== ""
                text: job.model || ""
                tone: "neutral"
            }
            Chip {
                visible: (job.size || "") !== ""
                text: job.size || ""
                tone: "neutral"
            }
        }

        TaosText {
            visible: (job.requester || "") !== ""
            Layout.fillWidth: true
            text: job.requester || ""
            font.pixelSize: Look.body
            color: Look.textSecondary
        }

        // Plain failure reason box (Section 5.5)
        Rectangle {
            visible: job.status === "failed" && (job.plainFailure || "") !== ""
            Layout.fillWidth: true
            implicitHeight: failCol.implicitHeight + Look.space3 * 2
            radius: Look.radiusControl
            color: Look.tint(Look.danger, 0.12)
            border.width: 1
            border.color: Look.tint(Look.danger, 0.30)

            ColumnLayout {
                id: failCol
                anchors { fill: parent; margins: Look.space3 }
                spacing: Look.space2

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Look.space2
                    Glyph { name: "alert"; size: 16; color: Look.danger; Layout.alignment: Qt.AlignTop }
                    TaosText {
                        Layout.fillWidth: true
                        text: job.plainFailure || ""
                        font.pixelSize: Look.bodyMedium
                        color: Look.text
                        wrapMode: Text.Wrap
                    }
                }

                RowLayout {
                    spacing: Look.space2
                    TaosButton {
                        visible: job.failureAction === "retry" && job.canAct === true
                        variant: "primary"
                        text: qsTr("Try again")
                        onClicked: root.engine.retryTask(root.jobId)
                    }
                    TaosButton {
                        visible: job.failureAction === "placement"
                        variant: "primary"
                        text: qsTr("Change where this runs")
                        onClicked: root.openPlacement()
                    }
                }
            }
        }

        // Actions for queued/waiting tasks
        RowLayout {
            visible: (job.status === "queued" || job.status === "blocked") && job.canAct === true && !root.engine.reconnecting
            Layout.fillWidth: true
            spacing: Look.space2

            TaosButton {
                visible: !root.confirmingCancel
                variant: "default"
                glyph: "arrow-up"
                text: qsTr("Move to front")
                onClicked: root.engine.bumpToFront(root.jobId)
            }
            TaosButton {
                visible: !root.confirmingCancel
                variant: "danger"
                glyph: "x"
                text: qsTr("Cancel")
                onClicked: root.confirmingCancel = true
            }
            TaosButton {
                visible: root.confirmingCancel
                variant: "danger"
                text: qsTr("Confirm cancel")
                onClicked: {
                    root.confirmingCancel = false
                    root.engine.cancelTask(root.jobId)
                }
            }
            TaosButton {
                visible: root.confirmingCancel
                variant: "ghost"
                text: qsTr("Keep")
                onClicked: root.confirmingCancel = false
            }
        }

        // Full vertical StepTimeline
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Look.space2

            TaosText {
                text: qsTr("Steps")
                font.pixelSize: Look.body
                font.weight: Font.DemiBold
                color: Look.textSecondary
            }

            StepTimeline {
                Layout.fillWidth: true
                orientation: "vertical"
                steps: job.steps || []
            }
        }

        // Prompt text (if present)
        ColumnLayout {
            visible: (job.prompt || "") !== ""
            Layout.fillWidth: true
            spacing: Look.space1

            TaosText {
                text: qsTr("Prompt")
                font.pixelSize: Look.body
                font.weight: Font.DemiBold
                color: Look.textSecondary
            }
            TaosText {
                Layout.fillWidth: true
                text: job.prompt || ""
                font.pixelSize: Look.body
                color: Look.text
                wrapMode: Text.Wrap
            }
        }

        // Collapsed Technical details disclosure (Section 4.3 & 5.5)
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Look.space2

            TaosButton {
                variant: "ghost"
                compact: true
                text: root.showTechnical ? qsTr("Hide technical details") : qsTr("Technical details")
                glyph: root.showTechnical ? "chevron-up" : "chevron-down"
                onClicked: root.showTechnical = !root.showTechnical
            }

            Rectangle {
                visible: root.showTechnical
                Layout.fillWidth: true
                implicitHeight: techCol.implicitHeight + Look.space3 * 2
                radius: Look.radiusControl
                color: Look.field
                border.width: 1
                border.color: Look.hairline

                ColumnLayout {
                    id: techCol
                    anchors { fill: parent; margins: Look.space3 }
                    spacing: Look.space1

                    TaosText {
                        Layout.fillWidth: true
                        text: qsTr("Task ID: %1").arg(job.id || "")
                        font.family: Look.monoFamily
                        font.pixelSize: Look.small
                        color: Look.textSecondary
                        wrapMode: Text.WrapAnywhere
                    }
                    TaosText {
                        visible: (job.device || "") !== ""
                        Layout.fillWidth: true
                        text: qsTr("Device: %1").arg(job.device || "")
                        font.family: Look.monoFamily
                        font.pixelSize: Look.small
                        color: Look.textSecondary
                        wrapMode: Text.WrapAnywhere
                    }
                    TaosText {
                        visible: (job.error || "") !== ""
                        Layout.fillWidth: true
                        text: qsTr("Raw error: %1").arg(job.error || "")
                        font.family: Look.monoFamily
                        font.pixelSize: Look.small
                        color: Look.danger
                        wrapMode: Text.WrapAnywhere
                    }

                    Repeater {
                        model: job.rawEvents || []
                        delegate: TaosText {
                            required property var modelData
                            Layout.fillWidth: true
                            text: (modelData.time || "") + "  " + (modelData.state || "")
                                  + ((modelData.detail || "") !== "{}" ? "  " + modelData.detail : "")
                            font.family: Look.monoFamily
                            font.pixelSize: Look.caption
                            color: Look.textSecondary
                            wrapMode: Text.WrapAnywhere
                        }
                    }
                }
            }
        }
    }
}
