// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Settings view (Section 4.6): plain-English summary of queue rules, image engine picker
// populated strictly from API config, and collapsed Advanced numeric fields.
Flickable {
    id: root
    required property var engine
    property bool phone: false

    readonly property var cfg: engine.config || ({})
    property bool showAdvanced: false

    property string draftAgingS: String(cfg.agingAfterS !== undefined ? cfg.agingAfterS : 120)
    property string draftMaintS: String(cfg.agingAfterMaintenanceS !== undefined ? cfg.agingAfterMaintenanceS : 600)
    property string draftMaxWaitS: String(cfg.maxWaitS !== undefined ? cfg.maxWaitS : 900)
    property string draftBundleJobs: String(cfg.bundleMaxJobs !== undefined ? cfg.bundleMaxJobs : 5)
    property string draftBundleS: String(cfg.bundleMaxS !== undefined ? cfg.bundleMaxS : 60)
    property string draftMarginMb: String(cfg.baselineMarginMb !== undefined ? cfg.baselineMarginMb : 512)
    property string draftEngine: cfg.gpuImageEngine || ""

    onCfgChanged: {
        draftAgingS = String(cfg.agingAfterS !== undefined ? cfg.agingAfterS : 120)
        draftMaintS = String(cfg.agingAfterMaintenanceS !== undefined ? cfg.agingAfterMaintenanceS : 600)
        draftMaxWaitS = String(cfg.maxWaitS !== undefined ? cfg.maxWaitS : 900)
        draftBundleJobs = String(cfg.bundleMaxJobs !== undefined ? cfg.bundleMaxJobs : 5)
        draftBundleS = String(cfg.bundleMaxS !== undefined ? cfg.bundleMaxS : 60)
        draftMarginMb = String(cfg.baselineMarginMb !== undefined ? cfg.baselineMarginMb : 512)
        draftEngine = cfg.gpuImageEngine || ""
    }

    contentHeight: col.implicitHeight + Look.space6
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    function saveAll() {
        root.engine.saveConfig({
            agingAfterS: parseInt(draftAgingS, 10) || 120,
            agingAfterMaintenanceS: parseInt(draftMaintS, 10) || 600,
            maxWaitS: parseInt(draftMaxWaitS, 10) || 900,
            bundleMaxJobs: parseInt(draftBundleJobs, 10) || 5,
            bundleMaxS: parseInt(draftBundleS, 10) || 60,
            baselineMarginMb: parseInt(draftMarginMb, 10) || 512,
            gpuImageEngine: draftEngine
        })
    }

    function resetDefaults() {
        draftAgingS = "120"
        draftMaintS = "600"
        draftMaxWaitS = "900"
        draftBundleJobs = "5"
        draftBundleS = "60"
        draftMarginMb = "512"
    }

    ColumnLayout {
        id: col
        width: Math.min(parent.width, 640)
        spacing: Look.space4

        StatusBanner {
            Layout.fillWidth: true
            text: !root.engine.viewerIsAdmin ? qsTr("Only an admin can change these settings.") : ""
            tone: "neutral"
            glyph: "lock"
        }

        // Plain-English summary ("How the line works")
        GlassPanel {
            Layout.fillWidth: true
            implicitHeight: howCol.implicitHeight + Look.space4 * 2
            radius: Look.radiusCard

            ColumnLayout {
                id: howCol
                anchors { fill: parent; margins: Look.space4 }
                spacing: Look.space2

                TaosText {
                    text: qsTr("How the line works")
                    font.pixelSize: Look.cardTitle
                    font.weight: Font.DemiBold
                    color: Look.text
                }

                TaosText {
                    Layout.fillWidth: true
                    text: qsTr("Tasks that wait longer than %1 move up so they are never stuck behind new work.")
                        .arg(root.engine.formatDuration(Number(root.draftAgingS) || 120))
                    font.pixelSize: Look.bodyMedium
                    color: Look.textSecondary
                    wrapMode: Text.Wrap
                }

                TaosText {
                    Layout.fillWidth: true
                    text: qsTr("When an engine is already loaded, up to %1 similar tasks can run back to back (up to %2) before the card switches back.")
                        .arg(Number(root.draftBundleJobs) || 5)
                        .arg(root.engine.formatDuration(Number(root.draftBundleS) || 60))
                    font.pixelSize: Look.bodyMedium
                    color: Look.textSecondary
                    wrapMode: Text.Wrap
                }
            }
        }

        // Image engine picker (strictly from API config.imageEngines)
        GlassPanel {
            Layout.fillWidth: true
            implicitHeight: engCol.implicitHeight + Look.space4 * 2
            radius: Look.radiusCard

            ColumnLayout {
                id: engCol
                anchors { fill: parent; margins: Look.space4 }
                spacing: Look.space2

                TaosText {
                    text: qsTr("Image engine")
                    font.pixelSize: Look.cardTitle
                    font.weight: Font.DemiBold
                    color: Look.text
                }
                TaosText {
                    Layout.fillWidth: true
                    text: qsTr("Which installed engine handles image tasks on graphics cards.")
                    font.pixelSize: Look.body
                    color: Look.textSecondary
                    wrapMode: Text.Wrap
                }

                TaosCombo {
                    visible: (root.cfg.imageEngines || []).length > 0
                    Layout.fillWidth: true
                    enabled: root.engine.viewerIsAdmin
                    accessibleName: qsTr("Image engine")
                    model: root.cfg.imageEngines || []
                    currentIndex: Math.max(0, (root.cfg.imageEngines || []).indexOf(root.draftEngine))
                    onActivated: root.draftEngine = currentText
                }

                TaosText {
                    visible: (root.cfg.imageEngines || []).length === 0
                    Layout.fillWidth: true
                    text: qsTr("No image engines reported by the controller yet.")
                    font.pixelSize: Look.body
                    color: Look.textSecondary
                    wrapMode: Text.Wrap
                }
            }
        }

        // Collapsed Advanced numeric queue settings
        GlassPanel {
            Layout.fillWidth: true
            implicitHeight: advCol.implicitHeight + Look.space4 * 2
            radius: Look.radiusCard

            ColumnLayout {
                id: advCol
                anchors { fill: parent; margins: Look.space4 }
                spacing: Look.space3

                RowLayout {
                    Layout.fillWidth: true
                    TaosButton {
                        variant: "ghost"
                        compact: true
                        text: root.showAdvanced ? qsTr("Hide advanced") : qsTr("Advanced")
                        glyph: root.showAdvanced ? "chevron-up" : "chevron-down"
                        onClicked: root.showAdvanced = !root.showAdvanced
                    }
                    Item { Layout.fillWidth: true }
                    TaosButton {
                        visible: root.showAdvanced && root.engine.viewerIsAdmin
                        variant: "ghost"
                        compact: true
                        text: qsTr("Reset")
                        onClicked: root.resetDefaults()
                    }
                }

                GridLayout {
                    visible: root.showAdvanced
                    Layout.fillWidth: true
                    columns: root.phone ? 1 : 2
                    columnSpacing: Look.space4
                    rowSpacing: Look.space3

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Wait before moving up (seconds)"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftAgingS; placeholderText: "120"; onTextEdited: root.draftAgingS = text }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Background wait before moving up (seconds)"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftMaintS; placeholderText: "600"; onTextEdited: root.draftMaintS = text }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Longest wait before giving up (seconds)"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftMaxWaitS; placeholderText: "900"; onTextEdited: root.draftMaxWaitS = text }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Tasks in one batch"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftBundleJobs; placeholderText: "5"; onTextEdited: root.draftBundleJobs = text }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Longest batch (seconds)"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftBundleS; placeholderText: "60"; onTextEdited: root.draftBundleS = text }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Memory safety margin (MB)"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftMarginMb; placeholderText: "512"; onTextEdited: root.draftMarginMb = text }
                        TaosText {
                            Layout.fillWidth: true
                            text: qsTr("How close to its starting level a card's memory must return before the next step.")
                            font.pixelSize: Look.small
                            color: Look.textSecondary
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }
        }

        // Inline save error
        TaosText {
            visible: root.engine.saveError !== ""
            Layout.fillWidth: true
            text: root.engine.saveError
            font.pixelSize: Look.body
            color: Look.danger
            wrapMode: Text.Wrap
        }

        // Save button
        RowLayout {
            visible: root.engine.viewerIsAdmin
            Layout.fillWidth: true
            TaosButton {
                variant: "primary"
                text: qsTr("Save")
                onClicked: root.saveAll()
            }
            Item { Layout.fillWidth: true }
        }
    }
}
