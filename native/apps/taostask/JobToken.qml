// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One waiting task token/row with position, band chip, tabular wait time,
// Move to front, and Cancel (with inline confirm).
FocusScope {
    id: root
    property var job: ({})
    property bool actionsEnabled: true
    property bool isFirstInLine: false
    property bool phone: false
    property string inlineError: ""

    signal openJob(string jobId)
    signal bumpRequested(string jobId)
    signal cancelRequested(string jobId)

    property bool confirmingCancel: false

    implicitHeight: col.implicitHeight + Look.space2 * 2
    implicitWidth: 320
    activeFocusOnTab: true

    Accessible.role: Accessible.ListItem
    Accessible.name: qsTr("Number %1, %2, %3, waiting %4")
        .arg(job.displayPosition || 1)
        .arg(job.title || "")
        .arg(job.requester || "")
        .arg(job.waitText || "0:00")

    Keys.onReturnPressed: root.openJob(root.job.id)
    Keys.onPressed: function(e) {
        if ((e.modifiers & Qt.AltModifier) && e.key === Qt.Key_Up && root.canBump) {
            root.bumpRequested(root.job.id)
            e.accepted = true
        } else if (e.key === Qt.Key_Delete && root.canCancel) {
            root.confirmingCancel = true
            e.accepted = true
        }
    }

    readonly property bool canAct: root.actionsEnabled && (root.job.canAct === true)
    readonly property bool canBump: canAct && !root.isFirstInLine
    readonly property bool canCancel: canAct

    Rectangle {
        anchors.fill: parent
        radius: Look.radiusControl
        color: rowHover.containsMouse ? Look.hover : Look.field
        border.width: root.activeFocus ? 2 : 1
        border.color: root.activeFocus ? Look.focusRing : Look.hairline
        Behavior on color { ColorAnimation { duration: Look.fast } }
    }

    MouseArea {
        id: rowHover
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.openJob(root.job.id)
    }

    ColumnLayout {
        id: col
        anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space2; topMargin: Look.space2; bottomMargin: Look.space2 }
        spacing: Look.space1

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2

            // Tabular position badge
            Rectangle {
                implicitWidth: 26
                implicitHeight: 22
                radius: 6
                color: Look.raised
                border.width: 1
                border.color: Look.hairline
                TaosText {
                    anchors.centerIn: parent
                    text: "#" + (root.job.displayPosition || 1)
                    font.pixelSize: Look.small
                    font.weight: Font.DemiBold
                    color: Look.textSecondary
                    tabular: true
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                TaosText {
                    Layout.fillWidth: true
                    text: root.job.title || ""
                    font.pixelSize: root.phone ? Look.bodyMedium : Look.body
                    font.weight: Font.Medium
                    color: Look.text
                    elide: Text.ElideRight
                }
                TaosText {
                    Layout.fillWidth: true
                    text: root.job.requester || ""
                    font.pixelSize: root.phone ? Look.body : Look.small
                    color: Look.textSecondary
                    elide: Text.ElideRight
                }
            }

            Chip {
                visible: root.job.hasBand === true
                text: root.job.bandLabel || ""
                glyph: root.job.bandGlyph || ""
                tone: root.job.band === 0 ? "accent" : "neutral"
            }

            Chip {
                visible: root.job.aged === true
                text: qsTr("Waited a while")
                tone: "accent"
            }

            TaosText {
                text: root.job.waitText || "0:00"
                font.pixelSize: root.phone ? Look.body : Look.small
                color: Look.textSecondary
                tabular: true
            }

            // Actions (normal vs inline cancel confirm)
            RowLayout {
                visible: !root.confirmingCancel && root.canAct
                spacing: Look.space2

                TaosButton {
                    visible: root.canBump
                    variant: "ghost"
                    compact: !root.phone
                    implicitHeight: root.phone ? 48 : 28
                    glyph: "arrow-up"
                    text: root.phone ? "" : qsTr("Move to front")
                    accessibleName: qsTr("Move to front")
                    C.ToolTip.visible: hovered && !root.phone
                    C.ToolTip.text: qsTr("Run this before others in its group")
                    onClicked: root.bumpRequested(root.job.id)
                }

                TaosButton {
                    visible: root.canCancel
                    variant: "ghost"
                    compact: !root.phone
                    implicitHeight: root.phone ? 48 : 28
                    glyph: "x"
                    accessibleName: qsTr("Cancel task")
                    C.ToolTip.visible: hovered && !root.phone
                    C.ToolTip.text: qsTr("Take this task out of the line")
                    onClicked: root.confirmingCancel = true
                }
            }

            RowLayout {
                visible: root.confirmingCancel
                spacing: Look.space2
                TaosText {
                    text: qsTr("Cancel task?")
                    font.pixelSize: Look.small
                    color: Look.text
                }
                TaosButton {
                    variant: "danger"
                    compact: !root.phone
                    implicitHeight: root.phone ? 48 : 28
                    text: qsTr("Cancel")
                    onClicked: {
                        root.confirmingCancel = false
                        root.cancelRequested(root.job.id)
                    }
                }
                TaosButton {
                    variant: "ghost"
                    compact: !root.phone
                    implicitHeight: root.phone ? 48 : 28
                    text: qsTr("Keep")
                    onClicked: root.confirmingCancel = false
                }
            }
        }

        // Blocked sub-line (non-fatal)
        TaosText {
            visible: (root.job.status === "blocked") && (root.job.blockedReason || "") !== ""
            Layout.fillWidth: true
            text: root.job.blockedReason || ""
            font.pixelSize: Look.small
            color: Look.textSecondary
            wrapMode: Text.Wrap
        }

        // Inline refused action error
        TaosText {
            visible: root.inlineError !== ""
            Layout.fillWidth: true
            text: root.inlineError
            font.pixelSize: Look.small
            color: Look.danger
            wrapMode: Text.Wrap
        }
    }
}
