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
    objectName: "routine-" + root.routine.id
    /// The assignee's name; "" while the names are on their way; "Unknown" for an assignee nobody knows.
    readonly property string assigneeName: {
        const id = root.routine.assigneeId
        if (!id)
            return ""
        const names = root.engine.assigneeNames
        if (names && names[id] !== undefined)
            return names[id]
        return root.engine.assigneeNamesReady ? qsTr("Unknown") : ""
    }
    /// This routine's Run now is on its way.
    readonly property bool running: root.engine.triggering && root.engine.triggeringId === root.routine.id
    /// Ask the tab to open this routine in the edit form.
    signal edit()

    implicitHeight: Math.max(72, content.height + Look.space3 * 2)

    function formatTime(ts) {
        if (!ts || ts <= 0) return qsTr("never")
        return Format.relativeTime(ts * 1000)
    }

    // The controller's next run, in the person's own local time ("Today 17:00", "Tomorrow 04:00").
    function formatNextFire(ts) {
        return CronWords.nextRunWords(ts ? ts : 0)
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
            RoutineSwitch {
                objectName: "enabledSwitch-" + root.routine.id
                Layout.alignment: Qt.AlignVCenter
                narrow: root.narrow
                checked: root.routine.enabled
                enabled: root.engine.canManage && !root.confirmingDelete
                onFlipped: (on) => {
                    if (root.engine.canManage)
                        root.engine.toggleEnabled(root.routine.id, on)
                }
                Accessible.name: qsTr("Toggle enabled for %1").arg(root.routine.title)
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
                    showName: "showWebhookUrl"
                }
            }

            // On a phone the Show and Copy buttons reach 44 px: keep that reach off Run now and Delete below.
            Item { visible: root.narrow && root.routine.triggerKind === "webhook" && !!root.routine.webhookToken
                   Layout.preferredHeight: Look.space1 }

            // Assignee
            TaosText {
                visible: root.routine.assigneeId
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: root.assigneeName !== "" ? qsTr("Assignee: %1").arg(root.assigneeName) : qsTr("Assignee:")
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

            // Edit: opens the create/edit form pre-filled with this routine.
            TaosButton {
                objectName: "editRoutine-" + root.routine.id
                visible: root.engine.canManage && !root.confirmingDelete
                text: qsTr("Edit")
                variant: "ghost"
                compact: root.narrow
                onClicked: root.edit()
                Accessible.name: qsTr("Edit %1").arg(root.routine.title)
            }

            // Run now. While this routine's Run now is on its way the same button stays in its place,
            // switched off, and says "Running". The other rows keep Run now, switched off meanwhile.
            TaosButton {
                objectName: "runNow-" + root.routine.id
                visible: root.engine.canManage && !root.confirmingDelete
                text: root.running ? qsTr("Running") : qsTr("Run now")
                variant: "primary"
                compact: root.narrow
                enabled: root.routine.enabled && !root.engine.triggering
                onClicked: root.engine.runNow(root.routine.id)
                Accessible.name: root.running ? qsTr("Running %1").arg(root.routine.title) : qsTr("Run %1 now").arg(root.routine.title)
            }

            // Delete button / confirm
            ColumnLayout {
                visible: root.engine.canManage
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
