// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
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
    Accessible.role: Accessible.ListItem
    Accessible.name: statusText.text + ". " + who.text + ". " + question.text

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

    ColumnLayout {
        id: col
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
        spacing: 6
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Chip {
                id: who
                text: root.row && root.row.agentHandle ? root.row.agentHandle : qsTr("Unknown")
                tone: "accent"
            }
            Chip {
                id: statusText
                text: root.row ? root.stateLabel(root.row.status) : ""
                tone: root.row ? root.stateTone(root.row.status) : "neutral"
            }
            Item { Layout.fillWidth: true }
        }
        TaosText {
            id: question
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
    focusPolicy: Qt.StrongFocus
    activeFocusOnTab: true
}
