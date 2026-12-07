// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A person or an agent: a round tile with the glyph of what it is, tinted by a colour taken from the name so
// two agents differ at a glance. Never a letter. Decorative: the row that holds it carries the name.
Rectangle {
    id: root
    property string name: ""
    property bool person: false           // a person (the signed-in user, usr_...) rather than an agent
    property real size: 22
    readonly property var tones: [Look.accent, Look.series1, Look.series2, Look.success, Look.warning]
    readonly property color tone: tones[Look.hashOf(name) % tones.length]
    width: size; height: size; radius: size / 2
    color: Look.tint(person ? Look.textSecondary : tone, 0.18)
    border.width: 1
    border.color: Look.tint(person ? Look.textSecondary : tone, 0.34)
    Accessible.ignored: true
    Glyph {
        anchors.centerIn: parent
        name: root.person ? "user" : "bot"
        size: root.size * 0.58
        stroke: 1.8
        color: root.person ? Look.textSecondary : root.tone
    }
}
