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
    property string localError: ""

    function numText(v) {
        return (v !== undefined && v !== null && v !== "" && Number(v) >= 0) ? String(v) : ""
    }

    property string draftAgingS: numText(cfg.agingAfterS)
    property string draftMaintS: numText(cfg.agingAfterMaintenanceS)
    property string draftMaxWaitS: numText(cfg.maxWaitS)
    property string draftBundleJobs: numText(cfg.bundleMaxJobs)
    property string draftBundleS: numText(cfg.bundleMaxS)
    property string draftMarginMb: numText(cfg.baselineMarginMb)
    property string draftEngine: cfg.gpuImageEngine || ""

    function syncFromConfig() {
        draftAgingS = numText(cfg.agingAfterS)
        draftMaintS = numText(cfg.agingAfterMaintenanceS)
        draftMaxWaitS = numText(cfg.maxWaitS)
        draftBundleJobs = numText(cfg.bundleMaxJobs)
        draftBundleS = numText(cfg.bundleMaxS)
        draftMarginMb = numText(cfg.baselineMarginMb)
        draftEngine = cfg.gpuImageEngine || ""
        localError = ""
    }

    onCfgChanged: syncFromConfig()

    contentHeight: col.implicitHeight + Look.space6
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    function parseWhole(text, allowZero) {
        const trimmed = (text || "").trim()
        if (!/^\d+$/.test(trimmed))
            return -1
        const n = parseInt(trimmed, 10)
        if (!isFinite(n) || (allowZero ? n < 0 : n <= 0))
            return -1
        return n
    }

    function saveAll() {
        localError = ""
        const payload = {}
        const specs = [
            { key: "agingAfterS", raw: draftAgingS, orig: cfg.agingAfterS, allowZero: false, label: qsTr("Wait before moving up") },
            { key: "agingAfterMaintenanceS", raw: draftMaintS, orig: cfg.agingAfterMaintenanceS, allowZero: false, label: qsTr("Background wait before moving up") },
            { key: "maxWaitS", raw: draftMaxWaitS, orig: cfg.maxWaitS, allowZero: false, label: qsTr("Longest wait before giving up") },
            { key: "bundleMaxJobs", raw: draftBundleJobs, orig: cfg.bundleMaxJobs, allowZero: false, label: qsTr("Tasks in one batch") },
            { key: "bundleMaxS", raw: draftBundleS, orig: cfg.bundleMaxS, allowZero: false, label: qsTr("Longest batch") },
            { key: "baselineMarginMb", raw: draftMarginMb, orig: cfg.baselineMarginMb, allowZero: true, label: qsTr("Memory safety margin") }
        ]
        for (let i = 0; i < specs.length; i++) {
            const s = specs[i]
            const trimmed = (s.raw || "").trim()
            if (trimmed === "") {
                if (s.orig !== undefined && s.orig !== null && s.orig !== "") {
                    localError = qsTr("%1 cannot be blank. Enter a whole number.").arg(s.label)
                    return
                }
                continue
            }
            const val = parseWhole(trimmed, s.allowZero)
            if (val < 0) {
                localError = s.allowZero
                    ? qsTr("%1 must be zero or a positive whole number.").arg(s.label)
                    : qsTr("%1 must be a positive whole number.").arg(s.label)
                return
            }
            payload[s.key] = val
        }
        if (draftEngine !== "")
            payload.gpuImageEngine = draftEngine
        root.engine.saveConfig(payload)
    }

    readonly property string effectiveError: localError !== "" ? localError : root.engine.saveError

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
                    visible: root.parseWhole(root.draftAgingS, false) > 0
                    Layout.fillWidth: true
                    text: qsTr("Tasks that wait longer than %1 move up so they are never stuck behind new work.")
                        .arg(root.engine.formatDuration(root.parseWhole(root.draftAgingS, false)))
                    font.pixelSize: Look.bodyMedium
                    color: Look.textSecondary
                    wrapMode: Text.Wrap
                }

                TaosText {
                    visible: root.parseWhole(root.draftBundleJobs, false) > 0 && root.parseWhole(root.draftBundleS, false) > 0
                    Layout.fillWidth: true
                    text: qsTr("When an engine is already loaded, up to %1 similar tasks can run back to back (up to %2) before the card switches back.")
                        .arg(root.parseWhole(root.draftBundleJobs, false))
                        .arg(root.engine.formatDuration(root.parseWhole(root.draftBundleS, false)))
                    font.pixelSize: Look.bodyMedium
                    color: Look.textSecondary
                    wrapMode: Text.Wrap
                }

                TaosText {
                    visible: root.parseWhole(root.draftAgingS, false) <= 0
                        && (root.parseWhole(root.draftBundleJobs, false) <= 0 || root.parseWhole(root.draftBundleS, false) <= 0)
                    Layout.fillWidth: true
                    text: qsTr("Queue rules will appear here once the controller reports its settings.")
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
                        onClicked: root.syncFromConfig()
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
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftAgingS; placeholderText: qsTr("Not set"); onTextEdited: { root.draftAgingS = text; root.localError = "" } }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Background wait before moving up (seconds)"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftMaintS; placeholderText: qsTr("Not set"); onTextEdited: { root.draftMaintS = text; root.localError = "" } }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Longest wait before giving up (seconds)"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftMaxWaitS; placeholderText: qsTr("Not set"); onTextEdited: { root.draftMaxWaitS = text; root.localError = "" } }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Tasks in one batch"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftBundleJobs; placeholderText: qsTr("Not set"); onTextEdited: { root.draftBundleJobs = text; root.localError = "" } }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Longest batch (seconds)"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftBundleS; placeholderText: qsTr("Not set"); onTextEdited: { root.draftBundleS = text; root.localError = "" } }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        TaosText { text: qsTr("Memory safety margin (MB)"); font.pixelSize: Look.body; color: Look.textSecondary }
                        TaosField { Layout.fillWidth: true; enabled: root.engine.viewerIsAdmin; text: root.draftMarginMb; placeholderText: qsTr("Not set"); onTextEdited: { root.draftMarginMb = text; root.localError = "" } }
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
            visible: root.effectiveError !== ""
            Layout.fillWidth: true
            text: root.effectiveError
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
