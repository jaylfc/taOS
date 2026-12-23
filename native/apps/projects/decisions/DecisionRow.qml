// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0

// One decision row in the project Decisions list.
Rectangle {
    id: root
    required property var row
    required property bool selected
    property bool narrow: false
    signal opened()

    radius: Look.radiusPanel
    color: mouse.containsMouse ? Look.hover : (selected ? Look.raised : Look.card)
    border.width: root.activeFocus ? 2 : 1
    border.color: root.activeFocus ? Look.focusRing : (selected ? Look.accent : Look.hairline)
    implicitHeight: col.implicitHeight + 20
    objectName: "decisionRow-" + (row && row.id ? row.id : "none")
    Accessible.role: Accessible.ListItem
    Accessible.name: (row ? stateLabel(row.status) : "") + ". " + (row && row.agentHandle ? row.agentHandle : qsTr("Unknown")) + ". " + (row && row.question ? row.question : qsTr("No question"))
    Accessible.description: row && row.answerText ? qsTr("Answer: %1").arg(row.answerText) : qsTr("No answer yet")
    focusPolicy: Qt.StrongFocus
    activeFocusOnTab: true

    function stateLabel(s) {
        if (s === "pending") return qsTr("Open")
        if (s === "answered") return qsTr("Answered")
        if (s === "expired") return qsTr("Expired")
        if (s === "superseded") return qsTr("Superseded")
        if (s === "withdrawn") return qsTr("Withdrawn")
        return qsTr("Unknown")
    }
    function stateTone(s) {
        if (s === "pending") return "warning"
        if (s === "answered") return "success"
        return "neutral"
    }
    function timeLabel(ts) {
        if (!ts || ts <= 0) return qsTr("Unknown time")
        return Format.relativeTime(ts, Format.tick)
    }

    ColumnLayout {
        id: col
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
        spacing: 6
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Chip {
                text: root.row && root.row.agentHandle ? root.row.agentHandle : qsTr("Unknown")
                tone: "accent"
                accessibleName: qsTr("Asked by %1").arg(root.row && root.row.agentHandle ? root.row.agentHandle : qsTr("Unknown"))
            }
            Chip {
                text: root.row ? root.stateLabel(root.row.status) : ""
                tone: root.row ? root.stateTone(root.row.status) : "neutral"
                accessibleName: qsTr("State: %1").arg(root.row ? root.stateLabel(root.row.status) : "")
            }
            Item { Layout.fillWidth: true }
            TaosText {
                text: root.row ? root.timeLabel(root.row.stamp || root.row.createdAt) : ""
                font.pixelSize: Look.caption
                color: Look.textTertiary
            }
        }
        TaosText {
            Layout.fillWidth: true
            text: root.row && root.row.question ? root.row.question : qsTr("No question")
            wrapMode: Text.Wrap
            maximumLineCount: root.narrow ? 3 : 2
            elide: Text.ElideRight
            font.pixelSize: Look.body
            font.weight: Font.Medium
        }
        TaosText {
            Layout.fillWidth: true
            visible: !!(root.row && root.row.answerText)
            text: root.row && root.row.answerText ? qsTr("Answer: %1").arg(root.row.answerText) : ""
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            font.pixelSize: Look.small
            color: Look.textSecondary
        }
        TaosText {
            visible: !!(root.row && root.row.status === "pending")
            text: qsTr("No answer yet")
            font.pixelSize: Look.small
            color: Look.textTertiary
        }
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        onClicked: { root.forceActiveFocus(); root.opened() }
    }
    Keys.onReturnPressed: root.opened()
    Keys.onEnterPressed: root.opened()
    Keys.onSpacePressed: root.opened()
}
