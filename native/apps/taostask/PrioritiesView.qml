// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Priorities view (Section 4.4): waiting jobs grouped by band 0..4 (or flat when bands absent).
Flickable {
    id: root
    required property var engine
    property bool phone: false

    signal openJob(string jobId)

    contentHeight: col.implicitHeight + Look.space6
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    readonly property var prio: engine.priorities || ({ empty: true, hasBands: false, bands: [], flatJobs: [] })

    ColumnLayout {
        id: col
        width: Math.min(parent.width, Look.contentMax)
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Look.space4

        EmptyState {
            visible: root.prio.empty === true
            Layout.fillWidth: true
            Layout.topMargin: Look.space5
            glyph: "rows"
            title: qsTr("Nothing is waiting")
            detail: qsTr("When tasks line up, you can choose what goes first here.")
        }

        // Grouped bands 0..4
        Repeater {
            model: (root.prio.hasBands === true && root.prio.empty !== true) ? (root.prio.bands || []) : []
            delegate: GlassPanel {
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: bandCol.implicitHeight + Look.space4 * 2
                radius: Look.radiusCard

                ColumnLayout {
                    id: bandCol
                    anchors { fill: parent; margins: Look.space4 }
                    spacing: Look.space3

                    // BandHeader
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Look.space2
                        Glyph {
                            name: modelData.glyph || "rows"
                            size: 16
                            color: modelData.band === 0 ? Look.accent : Look.textSecondary
                        }
                        TaosText {
                            text: modelData.label || ""
                            font.pixelSize: Look.cardTitle
                            font.weight: Font.DemiBold
                            color: Look.text
                        }
                        Chip {
                            text: String(modelData.count || 0)
                            tone: modelData.band === 0 ? "accent" : "neutral"
                        }
                        TaosText {
                            visible: !root.phone
                            Layout.fillWidth: true
                            text: modelData.subtitle || ""
                            font.pixelSize: Look.small
                            color: Look.textSecondary
                            elide: Text.ElideRight
                        }
                    }

                    Repeater {
                        model: modelData.jobs || []
                        delegate: RowLayout {
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            spacing: Look.space2

                            JobToken {
                                Layout.fillWidth: true
                                job: modelData
                                isFirstInLine: index === 0
                                actionsEnabled: !root.engine.reconnecting
                                phone: root.phone
                                inlineError: (root.engine.actionErrorJobId === modelData.id) ? root.engine.actionError : ""
                                onOpenJob: function(id) { root.openJob(id) }
                                onBumpRequested: function(id) { root.engine.bumpToFront(id) }
                                onCancelRequested: function(id) { root.engine.cancelTask(id) }
                            }

                            TaosCombo {
                                visible: !root.phone && modelData.canAct === true && !root.engine.reconnecting
                                Layout.preferredWidth: 128
                                accessibleName: qsTr("Change priority group")
                                model: [
                                    { label: qsTr("Live"), value: 0 },
                                    { label: qsTr("Interactive"), value: 1 },
                                    { label: qsTr("App"), value: 2 },
                                    { label: qsTr("Agent"), value: 3 },
                                    { label: qsTr("Batch"), value: 4 }
                                ]
                                textRole: "label"
                                valueRole: "value"
                                currentIndex: Math.max(0, Math.min(4, modelData.band || 0))
                                onActivated: root.engine.changeBand(modelData.id, currentIndex)
                            }
                        }
                    }
                }
            }
        }

        // Flat list fallback when band metadata is absent
        GlassPanel {
            visible: root.prio.hasBands !== true && root.prio.empty !== true
            Layout.fillWidth: true
            implicitHeight: flatCol.implicitHeight + Look.space4 * 2
            radius: Look.radiusCard

            ColumnLayout {
                id: flatCol
                anchors { fill: parent; margins: Look.space4 }
                spacing: Look.space2

                Repeater {
                    model: root.prio.flatJobs || []
                    delegate: JobToken {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        job: modelData
                        isFirstInLine: index === 0
                        actionsEnabled: !root.engine.reconnecting
                        phone: root.phone
                        inlineError: (root.engine.actionErrorJobId === modelData.id) ? root.engine.actionError : ""
                        onOpenJob: function(id) { root.openJob(id) }
                        onBumpRequested: function(id) { root.engine.bumpToFront(id) }
                        onCancelRequested: function(id) { root.engine.cancelTask(id) }
                    }
                }
            }
        }
    }
}
