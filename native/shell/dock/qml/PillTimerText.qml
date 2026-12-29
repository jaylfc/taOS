// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The time left, counted down here from the deadline taos-pilld keeps. Ticks only while `ticking`.
Text {
    id: tt
    property var timer: ({})
    property bool ticking: false
    property double now: Date.now()
    readonly property bool counting: ticking && timer.paused !== true && timer.endsAtMs > 0
    readonly property double leftMs: timer.paused !== true && timer.endsAtMs > 0
                                     ? Math.max(0, timer.endsAtMs - now) : (timer.remainingMs || 0)
    function clock(ms) {
        var s = Math.ceil(ms / 1000)
        var h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, sec = s % 60
        var two = function (n) { return (n < 10 ? "0" : "") + n }
        return h > 0 ? h + ":" + two(m) + ":" + two(sec) : m + ":" + two(sec)
    }
    text: clock(leftMs)
    textFormat: Text.PlainText
    font.features: ({ "tnum": 1 })
    onTimerChanged: now = Date.now()
    onCountingChanged: now = Date.now()
    Timer {
        interval: 1000
        repeat: true
        running: tt.counting
        onTriggered: tt.now = Date.now()
    }
}
