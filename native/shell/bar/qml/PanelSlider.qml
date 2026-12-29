// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The thick volume slider with its mute button sitting on the fill.
Item {
    id: p
    property alias value: s.value
    property alias label: s.label
    property bool muted: false
    property string glyph: "speaker"
    property string level: "high"
    property string muteLabel: ""
    property string sliderId: ""
    property string muteId: ""
    signal moved(int value)
    signal muteToggled(bool muted)

    width: parent ? parent.width : 360
    height: 38

    ThickSlider {
        id: s
        objectName: p.sliderId
        anchors.fill: parent
        dimmed: p.muted
        valueText: p.muted ? qsTr("Muted") : qsTr("%1 %").arg(Math.round(shown))
        onMoved: function (v) { p.moved(v) }
    }
    MuteButton {
        objectName: p.muteId
        x: 4
        anchors.verticalCenter: parent.verticalCenter
        glyph: p.glyph
        level: p.level
        muted: p.muted
        color: s.iconColor
        label: p.muteLabel
        onToggled: function (m) { p.muteToggled(m) }
    }
}
