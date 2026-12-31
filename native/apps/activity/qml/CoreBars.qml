// SPDX-License-Identifier: AGPL-3.0-or-later
// One small bar per core. A tap, or Left and Right on the focused group, picks a core: `picked` then says its
// numbers, so nothing is told by hovering or by height alone.
import QtQuick
import Taos.Apps 1.0
import Taos.Style 1.0

Item {
    id: root
    objectName: "coreBars"
    property var cores: []            // {core, load_percent, freq_khz?}
    property int current: -1
    property int maxWidth: 190
    readonly property int gap: cores.length > 16 ? 1 : 3
    readonly property int barWidth: cores.length ? Math.max(2, Math.min(11, Math.floor((maxWidth - (cores.length - 1) * gap) / cores.length))) : 0
    property string machine: ""
    readonly property string accessibleName: machine !== "" ? qsTr("Load of each core on %1").arg(machine) : qsTr("Load of each core")
    readonly property string accessibleDescription: cores.map(describe).join(". ")
    readonly property string picked: current >= 0 && current < cores.length ? describe(cores[current]) : ""
    function describe(c) {
        var load = (c.load_percent === undefined || c.load_percent === null) ? null : c.load_percent
        var out = load === null ? qsTr("core %1: not known").arg(c.core)
                                : qsTr("core %1: %2 %").arg(c.core).arg(Math.round(load))
        if (c.freq_khz > 0) out += ", " + qsTr("%1 GHz").arg((c.freq_khz / 1000000).toFixed(1))
        return out
    }
    function step(d) { if (cores.length) current = (Math.max(current, d > 0 ? -1 : 0) + d + cores.length) % cores.length }

    implicitWidth: cores.length * (barWidth + gap) - gap
    implicitHeight: Look.coreHeight
    activeFocusOnTab: cores.length > 0
    Keys.onLeftPressed: step(-1)
    Keys.onRightPressed: step(1)
    Accessible.role: Accessible.List
    Accessible.name: accessibleName
    Accessible.description: accessibleDescription
    TouchTarget {}

    Rectangle {
        anchors { fill: parent; margins: -4 }
        radius: Look.radiusControl
        color: "transparent"; border.width: 2; border.color: Look.focusRing
        visible: root.activeFocus
    }
    Row {
        spacing: root.gap
        Repeater {
            model: root.cores.length
            Rectangle {
                id: bar
                required property int index
                readonly property real load: {
                    var v = root.cores[index] ? root.cores[index].load_percent : null
                    return (v === undefined || v === null) ? 0 : Math.max(0, Math.min(100, v))
                }
                width: root.barWidth; height: Look.coreHeight
                radius: Math.min(4, width / 2)
                color: Look.control
                border.width: root.current === index ? 1 : 0
                border.color: Look.text
                Rectangle {
                    anchors.bottom: parent.bottom
                    width: parent.width; height: parent.height * bar.load / 100
                    radius: parent.radius
                    color: bar.load < 80 ? Look.chart1 : bar.load < 95 ? Look.warning : Look.danger
                }
            }
        }
    }
    MouseArea {
        anchors.fill: parent
        onClicked: (m) => {
            root.current = Math.max(0, Math.min(root.cores.length - 1, Math.floor(m.x / (root.barWidth + root.gap))))
            root.forceActiveFocus()
        }
    }
}
