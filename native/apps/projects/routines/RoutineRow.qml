// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// One routine row: title, trigger kind, schedule in words, assignee, last/next run, enabled switch,
// run now, delete. On phone the webhook URL opens in a sheet.
Item {
    id: root
    required property var routine        // {id, title, triggerKind, cronExpr, webhookToken, enabled, lastFired, nextFire, assigneeId}
    required property var engine         // RoutinesEngine
    property bool narrow: false
    property bool confirmingDelete: false

    implicitHeight: Math.max(72, content.height + Look.space3 * 2)

    function formatTime(ts) {
        if (!ts || ts <= 0) return qsTr("never")
        return Format.relativeTime(ts * 1000)
    }

    function formatNextFire(ts) {
        if (!ts || ts <= 0) return qsTr("—")
        const diff = ts * 1000 - Date.now()
        if (diff <= 0) return qsTr("due now")
        const mins = Math.round(diff / 60000)
        if (mins < 60) return qsTr("in %1m").arg(mins)
        const hrs = Math.round(mins / 60)
        if (hrs < 24) return qsTr("in %1h").arg(hrs)
        return qsTr("in %1d").arg(Math.round(hrs / 24))
    }

    ColumnLayout {
        id: content
        width: parent.width
        spacing: Look.space2
        Layout.margins: Look.space4

        // Header: trigger kind badge, title, enabled switch
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2

            // Trigger kind badge
            Rectangle {
                Layout.alignment: Qt.AlignTop
                implicitWidth: triggerBadge.implicitWidth + Look.space3 * 2
                implicitHeight: triggerBadge.implicitHeight + Look.space2
                radius: Look.radiusControl
                color: root.routine.triggerKind === "cron" ? Look.tint(Look.accent, 0.14)
                           : root.routine.triggerKind === "webhook" ? Look.tint(Look.success, 0.14)
                           : Look.tint(Look.warning, 0.14)
                border.width: 1
                border.color: root.routine.triggerKind === "cron" ? Look.tint(Look.accent, 0.3)
                              : root.routine.triggerKind === "webhook" ? Look.tint(Look.success, 0.3)
                              : Look.tint(Look.warning, 0.3)
                TaosText {
                    id: triggerBadge
                    anchors.centerIn: parent
                    text: root.routine.triggerKind === "cron" ? qsTr("Schedule")
                            : root.routine.triggerKind === "webhook" ? qsTr("Webhook")
                            : qsTr("API")
                    font.pixelSize: Look.caption
                    font.weight: Font.Medium
                    color: root.routine.triggerKind === "cron" ? Look.accent
                           : root.routine.triggerKind === "webhook" ? Look.success
                           : Look.warning
                }
            }

            // Title
            TaosText {
                Layout.fillWidth: true
                text: root.routine.title
                elide: Text.ElideRight
                font.pixelSize: Look.bodyMedium
                font.weight: Font.DemiBold
            }

            // Enabled switch
            C.Switch {
                objectName: "enabledSwitch-" + root.routine.id
                Layout.alignment: Qt.AlignVCenter
                checked: root.routine.enabled
                enabled: root.engine.canManage && !root.confirmingDelete
                onClicked: {
                    if (root.engine.canManage) {
                        root.engine.toggleEnabled(root.routine.id, checked)
                    }
                }
                Accessible.name: qsTr("Toggle enabled for %1").arg(root.routine.title)
                Accessible.role: Accessible.Button
                Accessible.checked: checked
            }
        }

        // Schedule / assignee / last & next run
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4

            // Schedule in words (cron only)
            TaosText {
                visible: root.routine.triggerKind === "cron" && root.routine.cronExpr
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                property var desc: CronWords.describe(root.routine.cronExpr)
                text: desc.text + (desc.isCustom ? qsTr(" (Custom schedule)") : qsTr(" (UTC)"))
                font.pixelSize: Look.small
                color: desc.isCustom ? Look.warning : Look.textSecondary
            }

            // Webhook URL (webhook only)
            RowLayout {
                visible: root.routine.triggerKind === "webhook" && root.routine.webhookToken
                spacing: Look.space2
                TaosText {
                    text: qsTr("Copy address:")
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                }
                CopyField {
                    Layout.fillWidth: true
                    value: root.engine.baseUrl + "/api/webhooks/routines/" + root.routine.webhookToken
                    mono: true
                    wrap: true
                    label: ""
                    valueName: "webhookUrl"
                    copyName: "copyWebhookUrl"
                    copyAccessibleName: qsTr("Copy webhook URL")
                    masked: true
                }
            }

            // Assignee
            TaosText {
                visible: root.routine.assigneeId
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: qsTr("Assignee: %1").arg(root.routine.assigneeName || qsTr("Unknown"))
                font.pixelSize: Look.small
                color: Look.textTertiary
            }

            // Last run / Next run
            RowLayout {
                visible: root.routine.triggerKind === "cron"
                spacing: Look.space3
                TaosText {
                    text: qsTr("Last run: %1").arg(formatTime(root.routine.lastFired))
                    font.pixelSize: Look.small
                    color: Look.textTertiary
                }
                TaosText {
                    text: qsTr("Next run: %1").arg(formatNextFire(root.routine.nextFire))
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                }
            }
        }

        // Actions: Run now, Delete
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3
            Item { Layout.fillWidth: true }

            // Run now button
            TaosButton {
                visible: root.engine.canManage && !root.confirmingDelete && !root.engine.triggering
                text: qsTr("Run now")
                variant: "primary"
                compact: root.narrow
                enabled: root.routine.enabled
                onClicked: root.engine.runNow(root.routine.id)
                Accessible.name: qsTr("Run %1 now").arg(root.routine.title)
            }

            // Busy indicator while triggering
            Rectangle {
                visible: root.engine.triggering
                Layout.alignment: Qt.AlignVCenter
                implicitWidth: 16; implicitHeight: 16
                radius: 8
                color: Look.accent
                Accessible.ignored: true
                SequentialAnimation on rotation {
                    running: true; loops: Animation.Infinite
                    NumberAnimation { from: 0; to: 360; duration: 800; easing.type: Easing.Linear }
                }
                Glyph { anchors.centerIn: parent; name: "refresh"; size: 12; stroke: 2; color: Look.accentText }
            }

            // Delete button / confirm
            ColumnLayout {
                visible: root.engine.canManage && !root.engine.triggering
                spacing: Look.space1

                RowLayout {
                    spacing: Look.space2

                    TaosButton {
                        visible: !root.confirmingDelete
                        text: qsTr("Delete")
                        variant: "danger"
                        compact: root.narrow
                        onClicked: root.confirmingDelete = true
                        Accessible.name: qsTr("Delete %1").arg(root.routine.title)
                    }

                    TaosButton {
                        visible: root.confirmingDelete
                        text: qsTr("Cancel")
                        variant: "ghost"
                        compact: root.narrow
                        onClicked: root.confirmingDelete = false
                        Accessible.name: qsTr("Cancel delete")
                    }

                    TaosButton {
                        visible: root.confirmingDelete
                        text: qsTr("Delete")
                        variant: "danger"
                        compact: root.narrow
                        onClicked: {
                            root.engine.deleteRoutine(root.routine.id)
                            root.confirmingDelete = false
                        }
                        Accessible.name: qsTr("Confirm delete %1").arg(root.routine.title)
                    }
                }

                // Webhook warning in confirm state
                TaosText {
                    visible: root.confirmingDelete && root.routine.triggerKind === "webhook"
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: qsTr("Deleting this routine will stop the webhook address from working.")
                    font.pixelSize: Look.small
                    color: Look.warning
                    Accessible.role: Accessible.StaticText
                    Accessible.name: qsTr("Warning: deleting this webhook routine will stop the webhook address from working")
                }
            }
        }
    }
}
