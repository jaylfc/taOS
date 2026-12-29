// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// Previous, play or pause, next: only what the player offers. Every press goes through taos-pilld.
Row {
    id: tr
    property var media: ({})
    property bool compact: false
    property int focusedControl: -1
    spacing: compact ? 2 : 14

    PillKey {
        objectName: tr.visible && tr.media.canPrevious === true ? "pillMediaPrevious" : ""
        visible: tr.media.canPrevious === true
        implicitHeight: 32
        anchors.verticalCenter: parent.verticalCenter
        bare: true
        name: qsTr("Previous track")
        glyph: "M18 6v12l-9-6zM6 6v12"
        filledGlyph: true
        focusedByKeys: tr.focusedControl === 0
        onActivated: Pill.mediaControl("previous")
    }
    PillKey {
        objectName: tr.visible && tr.media.canPlayPause === true ? "pillMediaPlayPause" : ""
        visible: tr.media.canPlayPause === true
        implicitHeight: 32
        anchors.verticalCenter: parent.verticalCenter
        solid: !tr.compact
        bare: tr.compact
        name: tr.media.playing === true ? qsTr("Pause") : qsTr("Play")
        glyph: tr.media.playing === true ? "M7 5h3v14H7zM14 5h3v14h-3z" : "M8 5l11 7-11 7z"
        filledGlyph: true
        glyphSize: 15
        focusedByKeys: tr.focusedControl === 1
        onActivated: Pill.mediaControl("playpause")
    }
    PillKey {
        objectName: tr.visible && tr.media.canNext === true ? "pillMediaNext" : ""
        visible: tr.media.canNext === true
        implicitHeight: 32
        anchors.verticalCenter: parent.verticalCenter
        bare: true
        name: qsTr("Next track")
        glyph: "M6 6v12l9-6zM18 6v12"
        filledGlyph: true
        focusedByKeys: tr.focusedControl === 2
        onActivated: Pill.mediaControl("next")
    }
}
