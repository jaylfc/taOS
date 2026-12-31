// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import RemoteApp

Window {
    id: win
    width: 540; height: 1136
    visible: true
    color: Theme.ground
    title: appTitle
    property int streamState: 0      // Stream::State
    property string message: ""
    property bool turned: startTurned
    property real fullHeight: height   // without the keyboard
    property bool covered: false
    onHeightChanged: {
        if (!video.typing || height >= fullHeight) {
            fullHeight = height
            if (covered) { covered = false; video.typing = false }   // the keyboard was put away
        } else covered = true
    }
    signal retry()
    onStreamStateChanged: if (streamState !== 1) tools.open = false

    Item {
        id: stage
        width: win.turned ? win.fullHeight : win.width
        height: win.turned ? win.width : win.fullHeight
        // The keyboard covers the lower part: slide so that the pointer stays in sight.
        readonly property real pointerDown: win.turned ? video.pointer.x : video.pointer.y
        readonly property real slide: tools.open ? held : slideNow()
        property real held: 0   // still while the panel is open
        function slideNow() { return Math.max(0, Math.min(win.fullHeight - win.height, pointerDown + 90 - win.height)) }
        x: (win.width - width) / 2
        y: (win.fullHeight - height) / 2 - slide
        rotation: win.turned ? 90 : 0

        VideoItem {
            id: video
            objectName: "video"
            anchors.fill: parent
            focus: true
            opacity: win.streamState === 1 ? 1 : 0.35
            onTouched: { if (tools.open) tools.open = false; tools.wake() }
        }

        // The pointer of trackpad mode: drawn here, so it moves with the finger at once.
        Canvas {
            visible: video.trackpad && win.streamState === 1
            x: video.pointer.x; y: video.pointer.y
            width: 20; height: 28
            onPaint: {
                const c = getContext("2d")
                c.reset()
                c.beginPath()
                c.moveTo(1, 1); c.lineTo(1, 20); c.lineTo(6, 16); c.lineTo(9.5, 24)
                c.lineTo(13, 22.5); c.lineTo(9.5, 15); c.lineTo(16, 14.5); c.closePath()
                c.fillStyle = Theme.codePaper; c.fill()
                c.lineWidth = 1.5; c.strokeStyle = Theme.shadow; c.stroke()
            }
        }

        Column {
            anchors.centerIn: parent
            spacing: 14
            visible: win.streamState !== 1
            Text { anchors.horizontalCenter: parent.horizontalCenter; text: appTitle; color: Theme.text; font.pixelSize: 24; font.weight: Font.DemiBold }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(stage.width - 48, 420)
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: win.message !== "" ? win.message : "Opening on " + machineName + "..."
                color: Theme.textSecondary; font.pixelSize: 16
            }
            Tool { anchors.horizontalCenter: parent.horizontalCenter; visible: win.streamState === 3; label: "Try again"; onTapped: win.retry() }
        }

        // A tap beside the open panel closes it and goes no further.
        MouseArea { anchors.fill: parent; visible: tools.open; onPressed: tools.open = false }

        Item {
            id: tools
            property bool open: false
            property bool awake: true
            property bool placed: false
            property real wantX: 0
            property real wantY: 0
            // The part of the picture the keyboard leaves free.
            readonly property real endX: win.turned ? Math.min(stage.width, stage.slide + win.height) : stage.width
            readonly property real endY: win.turned ? stage.height : Math.min(stage.height, stage.slide + win.height)
            function wake() { awake = true; sleep.restart() }
            width: 52; height: 52
            x: Math.max(8, Math.min(placed ? wantX : stage.width, endX - width - 12))
            y: Math.max(8, Math.min(placed ? wantY : stage.height * 0.62, endY - height - 12))
            opacity: open || awake ? 0.95 : 0.35
            Behavior on opacity { NumberAnimation { duration: 250 } }
            Timer { id: sleep; interval: 3000; running: true; onTriggered: tools.awake = false }

            Rectangle {
                anchors.fill: parent; radius: 26
                color: Theme.raised; border.color: Theme.stroke; border.width: 1
                Grid {
                    anchors.centerIn: parent; columns: 3; spacing: 4
                    Repeater { model: 9; Rectangle { width: 4; height: 4; radius: 2; color: Theme.text } }
                }
            }
            MouseArea {
                anchors.fill: parent
                property point from
                property bool moving: false
                onPressed: m => { from = Qt.point(m.x, m.y); moving = false; tools.wake() }
                onPositionChanged: m => {
                    const dx = m.x - from.x, dy = m.y - from.y
                    if (!moving && Math.hypot(dx, dy) < 8) return
                    if (!moving) { tools.wantX = tools.x; tools.wantY = tools.y; tools.placed = true; moving = true }
                    tools.wantX = Math.max(8, Math.min(tools.x + dx, tools.endX - tools.width - 12))
                    tools.wantY = Math.max(8, Math.min(tools.y + dy, tools.endY - tools.height - 12))
                }
                onReleased: { if (!moving) { stage.held = stage.slideNow(); tools.open = !tools.open }; tools.wake() }
            }
        }

        Rectangle {
            id: panel
            visible: tools.open
            width: Math.min(stage.width - 16, flow.implicitWidth + 24, 372)
            height: flow.height + 24
            radius: 18; color: Theme.raised; border.color: Theme.stroke; border.width: 1
            x: Math.max(8, Math.min(tools.x + tools.width - width, tools.endX - width - 8))
            y: tools.y > height + 16 ? tools.y - height - 8 : tools.y + tools.height + 8
            MouseArea { anchors.fill: parent }
            Flow {
                id: flow
                x: 12; y: 12; width: 348; spacing: 8
                Tool { label: "Touch"; on: !video.trackpad; onTapped: video.trackpad = false }
                Tool { label: "Trackpad"; on: video.trackpad; onTapped: video.trackpad = true }
                Tool { label: "Keyboard"; on: video.typing; onTapped: { video.typing = !video.typing; tools.open = false } }
                Tool { label: "Turn"; on: win.turned; onTapped: { win.turned = !win.turned; tools.placed = false; tools.open = false } }
                Tool { label: "Ctrl"; on: video.ctrlKey > 0; locked: video.ctrlKey === 2; onTapped: video.tapSticky(0) }
                Tool { label: "Shift"; on: video.shiftKey > 0; locked: video.shiftKey === 2; onTapped: video.tapSticky(1) }
                Tool { label: "Alt"; on: video.altKey > 0; locked: video.altKey === 2; onTapped: video.tapSticky(2) }
                Tool { label: "Esc"; onTapped: video.tapKey(Qt.Key_Escape) }
                Tool { label: "Tab"; onTapped: video.tapKey(Qt.Key_Tab) }
                Tool { label: "Close"; onTapped: win.close() }
            }
        }
    }
}
