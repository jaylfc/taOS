// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The seven moving bars of the picture. They move only while `running`; still and low when not playing.
Row {
    id: bars
    property bool playing: false
    property bool running: false
    spacing: 3
    height: 20
    Repeater {
        model: [9, 16, 12, 20, 8, 15, 10]
        delegate: Item {
            required property int modelData
            required property int index
            width: 3
            height: bars.height
            Rectangle {
                id: bar
                width: 3
                radius: 2
                color: Theme.accent
                anchors.verticalCenter: parent.verticalCenter
                height: bars.playing ? parent.modelData : 4
                transform: Scale { id: squash; origin.x: 1.5; origin.y: bar.height / 2 }
                SequentialAnimation {
                    id: wave
                    running: bars.running
                    loops: Animation.Infinite
                    PauseAnimation { duration: bar.parent.index * 90 }
                    NumberAnimation { target: squash; property: "yScale"; to: 0.45; duration: 500; easing.type: Easing.InOutSine }
                    NumberAnimation { target: squash; property: "yScale"; to: 1; duration: 500; easing.type: Easing.InOutSine }
                    PauseAnimation { duration: (6 - bar.parent.index) * 90 }
                    onRunningChanged: if (!running) squash.yScale = 1
                }
            }
        }
    }
}
