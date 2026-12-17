// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// Segmented graphics memory meter: resident (series1), active task (accent), other (series2).
// When `known` is false (null snapshot), draws only the empty track and never implies zero.
Item {
    id: root
    property real totalMb: 0
    property real residentMb: 0      // what lives on the card
    property real taskMb: 0          // the running task's engine
    property real reservedMb: 0      // incoming engine's reservation during a swap
    property real otherMb: 0         // used but not attributed
    property bool known: true

    readonly property real usedMb: residentMb + taskMb + otherMb

    implicitHeight: 10
    implicitWidth: 240

    Accessible.role: Accessible.ProgressBar
    Accessible.name: known
        ? qsTr("%1 of %2 GB in use").arg((usedMb / 1024).toFixed(1)).arg(Math.max(1, Math.round(totalMb / 1024)))
        : qsTr("Memory use unknown")

    function part(mb) {
        if (!known || totalMb <= 0 || mb <= 0) return 0
        return Math.max(0, Math.min(1, mb / totalMb)) * width
    }

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: Look.tint(Look.text, 0.10)
    }

    Item {
        id: barClip
        anchors.fill: parent
        visible: root.known && root.totalMb > 0
        clip: true

        Row {
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
            spacing: 0

            Rectangle {
                id: resSeg
                width: root.part(root.residentMb)
                height: parent.height
                color: Look.series1
                Behavior on width { NumberAnimation { duration: Look.slow; easing.type: Look.ease } }
            }
            Rectangle {
                visible: resSeg.width > 1 && taskSeg.width > 1
                width: 1
                height: parent.height
                color: Look.ground
            }
            Rectangle {
                id: taskSeg
                width: root.part(root.taskMb)
                height: parent.height
                color: Look.accent
                Behavior on width { NumberAnimation { duration: Look.slow; easing.type: Look.ease } }
            }
            Rectangle {
                visible: (resSeg.width > 1 || taskSeg.width > 1) && reservedSeg.width > 1
                width: 1
                height: parent.height
                color: Look.ground
            }
            Rectangle {
                id: reservedSeg
                width: root.part(root.reservedMb)
                height: parent.height
                color: Look.tint(Look.accent, 0.35)
                Behavior on width { NumberAnimation { duration: Look.slow; easing.type: Look.ease } }
            }
            Rectangle {
                visible: (resSeg.width > 1 || taskSeg.width > 1 || reservedSeg.width > 1) && otherSeg.width > 1
                width: 1
                height: parent.height
                color: Look.ground
            }
            Rectangle {
                id: otherSeg
                width: root.part(root.otherMb)
                height: parent.height
                color: Look.series2
                Behavior on width { NumberAnimation { duration: Look.slow; easing.type: Look.ease } }
            }
        }

        CornerCaps {
            anchors.fill: parent
            radius: root.height / 2
            color: Look.card
        }
    }
}
