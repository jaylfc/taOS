// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Step timeline for a task: horizontal inside GpuLane, vertical inside TaskDetail Inspector.
Item {
    id: root
    property var steps: []
    property string orientation: "horizontal"     // horizontal | vertical
    property bool phone: false

    implicitHeight: orientation === "vertical" ? verticalCol.implicitHeight : horizRow.implicitHeight
    implicitWidth: orientation === "vertical" ? 280 : horizRow.implicitWidth

    Accessible.role: Accessible.List
    Accessible.name: qsTr("Task steps")

    function nodeFill(st) {
        if (st === "done") return Look.tint(Look.success, 0.16)
        if (st === "active") return Look.accent
        if (st === "problem") return Look.tint(Look.warning, 0.16)
        if (st === "failed") return Look.tint(Look.danger, 0.16)
        return "transparent"
    }
    function nodeBorder(st) {
        if (st === "done") return Look.success
        if (st === "active") return Look.accent
        if (st === "problem") return Look.warning
        if (st === "failed") return Look.danger
        return Look.hairline
    }
    function stateWord(st) {
        if (st === "done") return qsTr("done")
        if (st === "active") return qsTr("in progress")
        if (st === "problem") return qsTr("warning")
        if (st === "failed") return qsTr("failed")
        return qsTr("waiting")
    }

    // Horizontal layout (lane card)
    RowLayout {
        id: horizRow
        visible: root.orientation === "horizontal"
        anchors { left: parent.left; right: parent.right }
        spacing: 0

        Repeater {
            model: root.steps
            delegate: Item {
                required property var modelData
                required property int index
                readonly property string st: modelData.state || "waiting"
                readonly property bool isLast: index === root.steps.length - 1

                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                implicitHeight: hCol.implicitHeight
                Accessible.role: Accessible.ListItem
                Accessible.name: (modelData.label || "") + ", " + root.stateWord(st)
                                 + ((modelData.durationText || "") !== "" ? ", " + modelData.durationText : "")

                ColumnLayout {
                    id: hCol
                    anchors { left: parent.left; right: parent.right }
                    spacing: Look.space1

                    // Node + connector line
                    Item {
                        Layout.fillWidth: true
                        implicitHeight: 22

                        // Leading connector
                        Rectangle {
                            visible: index > 0
                            anchors { left: parent.left; right: dot.horizontalCenter; verticalCenter: dot.verticalCenter }
                            height: 2
                            color: (st === "done" || st === "active" || st === "problem" || st === "failed")
                                   ? Look.accent : Look.tint(Look.text, 0.10)
                            Behavior on color { ColorAnimation { duration: Look.base } }
                        }
                        // Trailing connector
                        Rectangle {
                            visible: !isLast
                            anchors { left: dot.horizontalCenter; right: parent.right; verticalCenter: dot.verticalCenter }
                            height: 2
                            color: st === "done" ? Look.accent : Look.tint(Look.text, 0.10)
                            Behavior on color { ColorAnimation { duration: Look.base } }
                        }

                        Rectangle {
                            id: dot
                            anchors.centerIn: parent
                            width: st === "active" ? 20 : 18
                            height: width
                            radius: width / 2
                            color: root.nodeFill(st)
                            border.width: st === "waiting" ? 1.5 : 1
                            border.color: root.nodeBorder(st)
                            scale: st === "active" ? 1.0 : 0.96
                            Behavior on scale { NumberAnimation { duration: Look.base; easing.type: Look.ease } }
                            Behavior on color { ColorAnimation { duration: Look.base } }

                            Glyph {
                                visible: st === "done"
                                anchors.centerIn: parent
                                name: "check"
                                size: 11
                                stroke: 2.5
                                color: Look.success
                            }
                            Glyph {
                                visible: st === "problem"
                                anchors.centerIn: parent
                                name: "alert"
                                size: 11
                                stroke: 2.2
                                color: Look.warning
                            }
                            Glyph {
                                visible: st === "failed"
                                anchors.centerIn: parent
                                name: "x"
                                size: 11
                                stroke: 2.4
                                color: Look.danger
                            }
                            Rectangle {
                                visible: st === "active"
                                anchors.centerIn: parent
                                width: 6; height: 6; radius: 3
                                color: Look.accentText
                            }
                        }
                    }

                    // Short label
                    TaosText {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        text: st === "done" && (modelData.doneLabel || "") !== "" ? modelData.doneLabel : (modelData.label || "")
                        font.pixelSize: root.phone ? Look.body : Look.small
                        font.weight: st === "active" ? Font.DemiBold : Font.Normal
                        color: st === "active" ? Look.text : (st === "failed" ? Look.danger : Look.textSecondary)
                        elide: Text.ElideRight
                        maximumLineCount: 2
                        wrapMode: Text.WordWrap
                    }

                    // Duration (tabular)
                    TaosText {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        visible: (modelData.durationText || "") !== ""
                        text: modelData.durationText || ""
                        font.pixelSize: root.phone ? Look.body : Look.small
                        color: st === "active" ? Look.accent : Look.textSecondary
                        tabular: true
                    }
                }
            }
        }
    }

    // Vertical layout (TaskDetail Inspector)
    ColumnLayout {
        id: verticalCol
        visible: root.orientation === "vertical"
        anchors { left: parent.left; right: parent.right }
        spacing: 0

        Repeater {
            model: root.steps
            delegate: Item {
                required property var modelData
                required property int index
                readonly property string st: modelData.state || "waiting"
                readonly property bool isLast: index === root.steps.length - 1

                Layout.fillWidth: true
                implicitHeight: Math.max(36, vTextCol.implicitHeight + Look.space3)
                Accessible.role: Accessible.ListItem
                Accessible.name: (modelData.label || "") + ", " + root.stateWord(st)
                                 + ((modelData.durationText || "") !== "" ? ", " + modelData.durationText : "")

                // Vertical track
                Rectangle {
                    visible: !isLast
                    x: 9
                    y: 22
                    width: 2
                    height: Math.max(0, parent.height - 20)
                    color: st === "done" ? Look.accent : Look.tint(Look.text, 0.10)
                }

                // Node circle
                Rectangle {
                    x: 0; y: 2
                    width: 20; height: 20; radius: 10
                    color: root.nodeFill(st)
                    border.width: st === "waiting" ? 1.5 : 1
                    border.color: root.nodeBorder(st)

                    Glyph { visible: st === "done"; anchors.centerIn: parent; name: "check"; size: 11; stroke: 2.5; color: Look.success }
                    Glyph { visible: st === "problem"; anchors.centerIn: parent; name: "alert"; size: 11; stroke: 2.2; color: Look.warning }
                    Glyph { visible: st === "failed"; anchors.centerIn: parent; name: "x"; size: 11; stroke: 2.4; color: Look.danger }
                    Rectangle { visible: st === "active"; anchors.centerIn: parent; width: 6; height: 6; radius: 3; color: Look.accentText }
                }

                ColumnLayout {
                    id: vTextCol
                    anchors { left: parent.left; right: parent.right; leftMargin: 30; top: parent.top }
                    spacing: 3

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Look.space2
                        TaosText {
                            Layout.fillWidth: true
                            text: st === "done" && (modelData.doneLabel || "") !== "" ? modelData.doneLabel : (modelData.label || "")
                            font.pixelSize: Look.bodyMedium
                            font.weight: st === "active" ? Font.DemiBold : Font.Medium
                            color: st === "failed" ? Look.danger : (st === "waiting" ? Look.textSecondary : Look.text)
                            wrapMode: Text.Wrap
                        }
                        TaosText {
                            visible: (modelData.durationText || "") !== ""
                            text: modelData.durationText || ""
                            font.pixelSize: Look.small
                            color: st === "active" ? Look.accent : Look.textSecondary
                            tabular: true
                        }
                    }

                    TaosText {
                        visible: st === "active"
                                 && ((modelData.activeSentence || "") !== (modelData.label || "") || (modelData.estimateText || "") !== "")
                        Layout.fillWidth: true
                        text: ((modelData.activeSentence || "") !== (modelData.label || "") ? modelData.activeSentence : "")
                              + ((modelData.estimateText || "") !== ""
                                 ? (((modelData.activeSentence || "") !== (modelData.label || "") ? " (" + modelData.estimateText + ")" : modelData.estimateText))
                                 : "")
                        font.pixelSize: Look.body
                        color: Look.textSecondary
                        wrapMode: Text.Wrap
                    }

                    ProgressTrack {
                        visible: st === "active"
                        Layout.fillWidth: true
                        Layout.topMargin: 2
                        indeterminate: (modelData.progress === undefined || modelData.progress < 0)
                        value: (modelData.progress !== undefined && modelData.progress >= 0) ? modelData.progress : 0
                        tone: "accent"
                    }

                    TaosText {
                        visible: (modelData.note || "") !== ""
                        Layout.fillWidth: true
                        text: modelData.note || ""
                        font.pixelSize: Look.body
                        color: st === "failed" ? Look.danger : (st === "problem" ? Look.warning : Look.textSecondary)
                        wrapMode: Text.Wrap
                    }
                }
            }
        }
    }
}
