// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A person or an agent in a round tile with the glyph of what it is. Never a letter. Decorative: the row that
// holds it carries the name. Two looks:
//  - the quiet one (default): a tinted tile, colour taken from the name, as the cards and lanes use it;
//  - `filled: true`: the new look, a full colour with a white glyph (or the person's picture). The colour is the
//    agent's own `agentColor`, else a steady one worked out from `key` (its id; the name when there is none).
Rectangle {
    id: root
    property string name: ""
    property bool person: false           // a person (the signed-in user, usr_...) rather than an agent
    property real size: 22
    property bool filled: false
    property string key: ""
    property color agentColor: "transparent"
    property bool offline: false          // filled look only: grey
    property string glyph: ""             // "" = what it is: user or bot
    property url picture: ""
    readonly property var tones: [Look.accent, Look.series1, Look.series2, Look.success, Look.warning]
    readonly property color tone: tones[Look.hashOf(name) % tones.length]
    readonly property color fill: offline ? Look.avatarOffline
                                : agentColor.a > 0 ? agentColor : Look.avatarColor(key !== "" ? key : name)
    readonly property bool pictured: filled && picture.toString() !== "" && probe.status === Image.Ready
    width: size; height: size; radius: size / 2
    implicitWidth: size; implicitHeight: size
    color: filled ? fill : Look.tint(person ? Look.textSecondary : tone, 0.18)
    border.width: filled ? 0 : 1
    border.color: Look.tint(person ? Look.textSecondary : tone, 0.34)
    Accessible.ignored: true
    Glyph {
        anchors.centerIn: parent
        visible: !root.pictured
        name: root.glyph !== "" ? root.glyph : root.person ? "user" : "bot"
        size: root.size * (root.filled ? 0.46 : 0.58)
        stroke: root.filled ? 2 : 1.8
        color: root.filled ? Look.avatarInk : root.person ? Look.textSecondary : root.tone
    }

    Image { id: probe; visible: false; source: root.filled ? root.picture : ""; asynchronous: true
            onStatusChanged: if (status === Image.Ready) disc.requestPaint() }
    // a Canvas, not a shader mask, so a picture is round on the software renderer too
    Canvas {
        id: disc
        anchors.fill: parent
        visible: root.pictured
        renderStrategy: Canvas.Immediate
        onAvailableChanged: requestPaint()
        onVisibleChanged: requestPaint()
        onWidthChanged: requestPaint()
        onPaint: {
            const c = getContext("2d")
            c.reset()
            if (!root.pictured) return
            const side = Math.min(probe.implicitWidth, probe.implicitHeight)
            c.beginPath()
            c.arc(width / 2, height / 2, width / 2, 0, Math.PI * 2)
            c.clip()
            c.drawImage(probe, (probe.implicitWidth - side) / 2, (probe.implicitHeight - side) / 2, side, side,
                        0, 0, width, height)
        }
    }
}
