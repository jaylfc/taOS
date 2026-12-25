// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0

// One decision row in the project Decisions list.
Rectangle {
    id: root
    required property var decision
    required property bool selected
    property bool narrow: false
    signal opened()

    radius: Look.radiusRow
    color: mouse.containsMouse ? Look.hover : (selected ? Look.raised : Look.card)
    border.width: root.activeFocus ? 2 : 1
    border.color: root.activeFocus ? Look.focusRing : (selected ? Look.accent : Look.hairline)
    implicitHeight: col.implicitHeight + 20
    objectName: "decisionRow-" + (decision && decision.id ? decision.id : "none")
    Accessible.role: Accessible.ListItem
    Accessible.name: (decision ? stateLabel(decision.status) : "") + ". " + (decision && decision.agentHandle ? decision.agentHandle : qsTr("Unknown")) + ". " + (decision && decision.question ? decision.question : qsTr("No question"))
    Accessible.description: decision && decision.answerText ? qsTr("Answer: %1").arg(decision.answerText) : qsTr("No answer yet")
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
                text: decision && decision.agentHandle ? decision.agentHandle : qsTr("Unknown")
                tone: "accent"
                accessibleName: qsTr("Asked by %1").arg(root.decision && root.decision.agentHandle ? root.decision.agentHandle : qsTr("Unknown"))
            }
            Chip {
                text: root.decision ? root.stateLabel(root.decision.status) : ""
                tone: root.decision ? root.stateTone(root.decision.status) : "neutral"
                accessibleName: qsTr("State: %1").arg(root.decision ? root.stateLabel(root.decision.status) : "")
            }
            Item { Layout.fillWidth: true }
            TaosText {
                text: root.decision ? root.timeLabel(root.decision.stamp || root.decision.createdAt) : ""
                font.pixelSize: Look.caption
                color: Look.textTertiary
            }
        }
        TaosText {
            Layout.fillWidth: true
            text: root.decision && root.decision.question ? root.decision.question : qsTr("No question")
            wrapMode: Text.Wrap
            maximumLineCount: root.narrow ? 3 : 2
            elide: Text.ElideRight
            font.pixelSize: Look.body
            font.weight: Font.Medium
        }
        TaosText {
            Layout.fillWidth: true
            visible: !!(root.decision && root.decision.answerText)
            text: root.decision && root.decision.answerText ? qsTr("Answer: %1").arg(root.decision.answerText) : ""
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            font.pixelSize: Look.small
            color: Look.textSecondary
        }
        TaosText {
            visible: !!(root.decision && root.decision.status === "pending")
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
