// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The position bar. taos-pilld says where the track was and when; this counts on from there while playing.
Item {
    id: seek
    property var media: ({})
    property bool ticking: false
    property double now: Date.now()
    readonly property double length: media.lengthMs || 0
    readonly property double position: Math.min(length, (media.positionMs || 0)
            + (media.playing === true && media.positionAtMs > 0 ? Math.max(0, now - media.positionAtMs) : 0))
    objectName: visible ? "pillMediaSeek" : ""
    // One stop for the keyboard: Left and Right move ten seconds, Home goes to the start, Enter does nothing.
    property bool focusedByKeys: false
    signal activated()
    function seekTo(ms) { Pill.seekMedia(Math.max(0, Math.min(length, ms)), media.track || 0) }
    function keyPressed(code) {
        if (code === Qt.Key_Left) seekTo(position - 10000)
        else if (code === Qt.Key_Right) seekTo(position + 10000)
        else if (code === Qt.Key_Home) seekTo(0)
        else return false
        return true
    }
    Accessible.role: Accessible.Slider
    Accessible.name: qsTr("Position in track")
    Accessible.onIncreaseAction: seekTo(position + 10000)
    Accessible.onDecreaseAction: seekTo(position - 10000)
    onMediaChanged: now = Date.now()

    Timer {
        interval: 1000
        repeat: true
        running: seek.ticking && seek.visible && seek.media.playing === true
        onRunningChanged: if (running) seek.now = Date.now()
        onTriggered: seek.now = Date.now()
    }
    Rectangle {
        anchors.fill: parent
        anchors.margins: -3
        radius: height / 2
        color: "transparent"
        visible: seek.focusedByKeys
        border.width: 2
        border.color: Theme.focusRing
    }
    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width
        height: 5
        radius: 3
        color: Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, Theme.variant === "light" ? 0.12 : 0.16)
        Rectangle {
            height: parent.height
            radius: 3
            color: Theme.accent
            width: seek.length > 0 ? parent.width * seek.position / seek.length : 0
        }
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: (e) => seek.seekTo(seek.length * e.x / width)
    }
}
