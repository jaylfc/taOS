// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Window
import Taos.OverviewDesktop

// A thin level bar. value is a percentage; below 0 means unknown and draws an empty track (the label beside
// it says "Not available"). Amber from 80 %, red from 92 % (and the label says so in words elsewhere).
Item {
    id: m
    property real value: -1
    property string label: ""
    // false for a reading that is not a fill level (a clock speed): no amber or red, a full bar is not a warning.
    property bool levels: true
    readonly property real zoom: Math.max(1, Math.min(1.25, Math.min(Window.width / 2560, Window.height / 880)))
    implicitHeight: Math.round(6 * Style.spacingFactor * zoom)
    Accessible.role: Accessible.ProgressBar
    Accessible.name: label
    Accessible.description: value < 0 ? qsTr("Not available") : Math.round(value) + "%"
    Rectangle { anchors.fill: parent; radius: height / 2; color: Style.track }
    Rectangle {
        visible: m.value >= 0
        height: parent.height; radius: height / 2
        width: Math.max(height, parent.width * Math.min(100, Math.max(0, m.value)) / 100)
        color: !m.levels ? Style.accent : m.value >= 92 ? Style.danger : m.value >= 80 ? Style.warning : Style.accent
        Behavior on width { enabled: !Style.reduceMotion; NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    }
}
