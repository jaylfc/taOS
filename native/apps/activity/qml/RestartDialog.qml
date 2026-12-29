// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0

// The recovery action's dialog: confirm, running, done (per-unit results) and
// error. The server returns the outcome; this only shows it.
Popup {
    id: dlg
    property var eng
    readonly property int phase: eng ? eng.restartPhase : 0
    modal: true
    focus: true
    parent: Overlay.overlay
    anchors.centerIn: Overlay.overlay
    width: Math.min(460, (parent ? parent.width : 460) - 32)
    padding: 22
    closePolicy: phase === ActivityEngine.RestartRunning ? Popup.NoAutoClose : Popup.CloseOnEscape
    onPhaseChanged: { if (phase !== ActivityEngine.RestartIdle) open(); else close() }
    onClosed: if (eng && eng.restartPhase !== ActivityEngine.RestartIdle) eng.dismissRestart()
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.base } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Look.fast } }
    Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle {
        radius: Look.radiusAsk
        color: Look.raised
        border.width: 1
        border.color: Look.glassStroke
    }
    function unitLabel(u) { return u.replace(/\.service$/, "") }

    contentItem: ColumnLayout {
        spacing: 14
        Accessible.role: Accessible.Dialog
        Accessible.name: qsTr("Restart AI services")
        // confirm
        ColumnLayout {
            visible: dlg.phase === ActivityEngine.RestartConfirm
            spacing: 12
            Layout.fillWidth: true
            TaosText { text: qsTr("Restart AI services?"); font.pixelSize: Look.title; font.weight: Font.DemiBold; Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
            TaosText {
                Layout.fillWidth: true
                text: dlg.eng ? dlg.eng.restartSummary() : ""
                wrapMode: Text.WordWrap
                color: Look.textSecondary
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 8
                PillButton { big: true; text: qsTr("Cancel"); onClicked: dlg.eng.dismissRestart() }
                PillButton { big: true; text: qsTr("Restart"); variant: "primary"; focus: true; onClicked: dlg.eng.confirmRestart() }
            }
        }
        // running
        RowLayout {
            visible: dlg.phase === ActivityEngine.RestartRunning
            spacing: 12
            BusyIndicator { running: parent.visible; implicitWidth: 28; implicitHeight: 28 }
            TaosText { text: qsTr("Restarting AI services…"); color: Look.textSecondary }
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Restarting AI services")
        }
        // done
        ColumnLayout {
            id: done
            visible: dlg.phase === ActivityEngine.RestartDone
            spacing: 12
            Layout.fillWidth: true
            readonly property var res: dlg.eng ? dlg.eng.restartResult : ({})
            readonly property var results: res.results || []
            readonly property var failed: res.failed || []
            readonly property var restarted: res.restarted || []
            TaosText {
                font.pixelSize: Look.title; font.weight: Font.DemiBold
                Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
                text: done.res.status === "noop" ? qsTr("Nothing to restart")
                    : done.failed.length === 0 ? qsTr("AI services restarted")
                    : done.restarted.length > 0 ? qsTr("Some AI services restarted") : qsTr("Could not restart AI services")
                color: done.failed.length === 0 ? Look.success : Look.warning
            }
            TaosText {
                visible: done.res.status === "noop"
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Look.textSecondary
                text: done.res.detail || qsTr("No managed AI backends are installed on this node.")
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                Accessible.role: Accessible.List
                Accessible.name: qsTr("Restart results")
                Repeater {
                    model: done.results
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 10
                        Accessible.role: Accessible.ListItem
                        Accessible.name: dlg.unitLabel(modelData.unit) + ", " + (modelData.ok ? qsTr("restarted") : (modelData.detail || qsTr("failed")))
                        TaosText { text: modelData.ok ? "✓" : "✗"; color: modelData.ok ? Look.success : Look.danger; font.weight: Font.Bold }
                        TaosText { text: dlg.unitLabel(modelData.unit); Layout.fillWidth: true; color: Look.textSecondary }
                        TaosText {
                            text: modelData.ok ? qsTr("restarted") : (modelData.detail || qsTr("failed"))
                            font.pixelSize: Look.caption; color: modelData.ok ? Look.success : Look.warning
                            Layout.maximumWidth: 220
                        }
                    }
                }
            }
            TaosText {
                visible: done.failed.length > 0
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                font.pixelSize: Look.small; color: Look.textTertiary
                text: qsTr("Some services could not be restarted automatically. They may need permissions %1 has not granted yet.").arg(dlg.eng ? dlg.eng.controllerLabel : qsTr("Controller"))
            }
            PillButton { big: true; text: qsTr("Close"); Layout.alignment: Qt.AlignRight; focus: true; onClicked: dlg.eng.dismissRestart() }
        }
        // error
        ColumnLayout {
            visible: dlg.phase === ActivityEngine.RestartError
            spacing: 12
            Layout.fillWidth: true
            TaosText { text: qsTr("Restart failed"); font.pixelSize: Look.title; font.weight: Font.DemiBold; color: Look.danger; Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
            TaosText {
                Layout.fillWidth: true
                text: dlg.eng ? dlg.eng.restartError : ""
                wrapMode: Text.WordWrap
                color: Look.textSecondary
                Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text
            }
            PillButton { big: true; text: qsTr("Close"); Layout.alignment: Qt.AlignRight; focus: true; onClicked: dlg.eng.dismissRestart() }
        }
    }
}
