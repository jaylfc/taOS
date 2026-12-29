// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Window
import Taos.OverviewDesktop

// A list row: an optional dot, the main words, a dimmer second line, and a short trailing value.
Item {
    id: r
    property string dot: ""                 // "" none, else a Dot state
    property color dotColor: "transparent"
    property string text: ""
    property string detail: ""
    property string value: ""
    property bool strong: false
    width: parent ? parent.width : 0
    readonly property real zoom: Math.max(1, Math.min(1.25, Math.min(Window.width / 2560, Window.height / 880)))
    implicitHeight: col.implicitHeight + Math.round(6 * Style.spacingFactor * zoom)
    Accessible.role: Accessible.StaticText
    Accessible.name: [text, detail, value].filter(function (x) { return x.length > 0 }).join(", ")

    Dot {
        id: d
        visible: r.dot.length > 0 || r.dotColor.a > 0
        state: r.dot
        custom: r.dotColor
        x: 0; y: first.y + (first.height - height) / 2
    }
    Column {
        id: col
        x: d.visible ? d.width + Math.round(10 * Style.spacingFactor * r.zoom) : 0
        width: r.width - x - (val.visible ? val.implicitWidth + 12 : 0)
        spacing: 1
        Label { id: first; width: parent.width; text: r.text; font.weight: r.strong ? Font.DemiBold : Font.Medium; Accessible.ignored: true }
        Label { width: parent.width; visible: r.detail.length > 0; role: "caption"; text: r.detail; Accessible.ignored: true }
    }
    Label {
        id: val
        visible: r.value.length > 0
        role: "data"
        color: Style.textSecondary
        text: r.value
        anchors.right: parent.right
        y: first.y
        Accessible.ignored: true
    }
}
