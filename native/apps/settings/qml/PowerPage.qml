// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0

// Power & display (tsk-6q742s): who is keeping the screen awake, the idle timers, and the
// two person switches. Reads the org.taos.IdleWatch daemon through Settings.idle (the same
// report the CLI and the bar use). Single column when the window is narrow (the phone layout);
// two columns of groups when there is room.
PageBase {
    id: page
    sectionId: "power"
    readonly property var idle: Settings.idle
    phase: idle.available ? "ready" : "error"
    message: idle.available ? "" : qsTr("The screen-awake service (taos-idle-watch) is not answering. It runs with the desktop session; start it or log out and back in.")
    onRetry: idle.reload()

    // The owner-report line, big: "Screen stays on: kept awake by Chromium (Internet apps) playing video".
    Rectangle {
        width: parent.width
        height: summaryRow.implicitHeight + 28
        radius: 10
        color: idle.blockers.length > 0 ? TaosStyle.raised : TaosStyle.surface
        border.width: 1
        border.color: idle.blockers.length > 0 ? TaosStyle.accent : TaosStyle.hairline
        Accessible.role: Accessible.AlertMessage
        Accessible.name: idle.summary
        RowLayout {
            id: summaryRow
            anchors { fill: parent; margins: 14 }
            spacing: 12
            // Coffee cup: full when something keeps the screen awake, empty when it can sleep.
            Item {
                Layout.preferredWidth: 34
                Layout.preferredHeight: 34
                Canvas {
                    id: cup
                    anchors.fill: parent
                    onPaint: {
                        var ctx = getContext("2d");
                        ctx.reset();
                        ctx.strokeStyle = TaosStyle.textSecondary;
                        ctx.lineWidth = 2;
                        // cup body
                        ctx.beginPath();
                        ctx.moveTo(6, 10); ctx.lineTo(8, 28); ctx.lineTo(24, 28); ctx.lineTo(26, 10); ctx.closePath();
                        ctx.stroke();
                        // handle
                        ctx.beginPath(); ctx.arc(27, 16, 5, -Math.PI / 2, Math.PI / 2); ctx.stroke();
                        // coffee fill when the screen stays on
                        if (idle.blockers.length > 0) {
                            ctx.fillStyle = TaosStyle.accent;
                            ctx.beginPath();
                            ctx.moveTo(8.5, 15); ctx.lineTo(9.6, 26); ctx.lineTo(22.4, 26); ctx.lineTo(23.5, 15); ctx.closePath();
                            ctx.fill();
                        }
                    }
                    Connections { target: idle; function onStateChanged() { cup.requestPaint() } }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Txt {
                    Layout.fillWidth: true
                    text: idle.summary.length ? idle.summary : qsTr("Screen can sleep.")
                    font.weight: Font.DemiBold
                    wrapMode: Text.WordWrap
                }
                Txt {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: {
                        if (!idle.available) return "";
                        var t = [];
                        if (idle.lockAfterSeconds > 0) t.push(qsTr("Lock after %1 s").arg(idle.lockAfterSeconds));
                        if (idle.screenOffAfterSeconds > 0) t.push(qsTr("Screen off after %1 s").arg(idle.screenOffAfterSeconds));
                        if (idle.idleState === "idle") t.push(qsTr("Idle now"));
                        return t.join(qsTr(" · "));
                    }
                    color: TaosStyle.textSecondary
                    font.pixelSize: 12
                    Layout.fillWidth: true
                }
            }
        }
    }

    // The blockers that are actually holding the screen awake (ignores applied).
    Group {
        heading: qsTr("Keeps the screen awake")
        footnote: idle.blockers.length === 0 ? qsTr("Nothing is holding the screen awake right now.") : ""
        Repeater {
            model: idle.blockers
            delegate: SRow {
                required property var modelData
                required property int index
                settingId: "power.blocker"
                linkable: false
                description: {
                    var who = modelData.appGroup.length ? modelData.appGroup : modelData.title;
                    if (modelData.appGroup.length && modelData.title.length) who += " " + modelData.title;
                    var kind = modelData.kind === "logind-inhibitor" ? qsTr("system inhibitor")
                             : modelData.kind === "synthetic-input" ? qsTr("synthetic input")
                             : qsTr("app");
                    return who + " (" + kind + ")";
                }
                RowLayout {
                    spacing: 8
                    Btn {
                        text: qsTr("Ignore this app")
                        enabled: modelData.appId.length > 0
                        visible: modelData.appId.length > 0
                        onClicked: idle.ignoreApp(modelData.appId)
                    }
                }
            }
        }
    }

    // The ignored ones, struck through, with a way back.
    Group {
        visible: idle.ignoredBlockers.length > 0
        heading: qsTr("Ignored apps")
        footnote: qsTr("These no longer keep the screen awake, but they are still listed.")
        Repeater {
            model: idle.ignoredBlockers
            delegate: SRow {
                required property var modelData
                settingId: "power.ignored"
                linkable: false
                description: {
                    var who = modelData.appGroup.length ? modelData.appGroup : (modelData.title.length ? modelData.title : modelData.appId);
                    return who;
                }
                RowLayout {
                    spacing: 8
                    Txt { text: qsTr("ignored"); color: TaosStyle.textSecondary; font.pixelSize: 12 }
                    Btn {
                        text: qsTr("Allow again")
                        onClicked: idle.removeIgnoredApp(modelData.appId.length ? modelData.appId : modelData.id)
                    }
                }
            }
        }
    }

    // The master switch.
    Group {
        heading: qsTr("Apps and the screen")
        SRow {
            settingId: "power.appsAllowed"
            linkable: true
            description: qsTr("Let apps (a video, a wake lock) keep the screen on. System inhibitors still apply.")
            Toggle {
                label: qsTr("Allow apps to keep the screen on")
                checked: idle.appsAllowed
                onFlipped: (on) => idle.setAppsAllowed(on)
            }
        }
    }
}