// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Dock

// The open pill: the approved picture's music card and timer row.
Column {
    id: card
    property var media: ({})
    property var timer: ({})
    property bool ticking: false
    property int focusedControl: -1     // index into the visible controls, in reading order
    readonly property bool hasMedia: media.id !== undefined
    readonly property bool hasTimer: timer.id !== undefined
    readonly property color fill: Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, Theme.variant === "light" ? 0.06 : 0.08)
    signal closeRequested()
    spacing: 8

    // The visible controls in reading order, for the keyboard.
    function controls() {
        var out = []
        var walk = function (item) {
            if (!item.visible) return
            if (item.activated !== undefined) out.push(item)
            for (var i = 0; i < item.children.length; i++) walk(item.children[i])
        }
        walk(card)
        return out
    }
    function mark() {
        var list = controls()
        for (var i = 0; i < list.length; i++) list[i].focusedByKeys = (i === focusedControl)
    }
    // The keyboard opens the card on its first button, not on the position bar.
    function firstStop() {
        var list = controls()
        for (var i = 0; i < list.length; i++) if (list[i].keyPressed === undefined) return i
        return 0
    }
    // A control that takes keys of its own (the position bar) gets them first. "" leaves the key to the dock.
    function key(code) {
        var c = controls()[focusedControl]
        if (c === undefined || c.keyPressed === undefined) return ""
        if (code === Qt.Key_Tab || code === Qt.Key_Down) return "next"
        return c.keyPressed(code) ? "used" : ""
    }
    onFocusedControlChanged: mark()
    Component.onCompleted: mark()

    Rectangle {
        objectName: "pillMediaCard"
        visible: card.hasMedia
        width: card.width
        height: 112
        radius: 16
        color: card.fill
        PillCover {
            id: art
            x: 12; y: 12
            width: 88; height: 88
            radius: 13
            media: card.media
        }
        Column {
            anchors.left: art.right
            anchors.leftMargin: 14
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.top: parent.top
            anchors.topMargin: 12
            spacing: 7
            Column {
                width: parent.width - 28
                Text {
                    objectName: "pillCardTitle"
                    width: parent.width
                    text: card.media.title || ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    maximumLineCount: 1
                    font.family: Theme.fontStack
                    font.pixelSize: Math.max(11, Math.round(Theme.fontSize * 14.5 / 13))
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                Text {
                    width: parent.width
                    text: card.media.artist || card.media.appName || ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    maximumLineCount: 1
                    font.family: Theme.fontStack
                    font.pixelSize: Math.max(10, Math.round(Theme.fontSize))
                    color: Theme.textSecondary
                }
            }
            Item {
                width: parent.width
                height: 12
                PillSeek {
                    anchors.fill: parent
                    visible: card.media.canSeek === true
                    media: card.media
                    ticking: card.ticking
                    onVisibleChanged: card.mark()
                }
            }
            PillTransport {
                anchors.horizontalCenter: parent.horizontalCenter
                media: card.media
            }
        }
        PillKey {
            objectName: card.hasMedia ? "pillCardClose" : ""
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.margins: 8
            implicitHeight: 26
            bare: true
            name: qsTr("Close")
            glyph: "M7 10l5 5 5-5"
            onActivated: card.closeRequested()
        }
    }

    Rectangle {
        objectName: "pillTimerRow"
        width: card.width
        height: 52
        radius: 16
        color: card.fill
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 14
            anchors.rightMargin: 9
            spacing: 8
            PillGlyph {
                width: 16; height: 16
                svgPath: "M12 6a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 10v4l2.5 2M9.5 2h5"
                color: Theme.textSecondary
            }
            Text {
                text: card.hasTimer ? (card.timer.ended === true ? qsTr("%1 done").arg(card.timer.title || "")
                                                                  : (card.timer.title || ""))
                                    : qsTr("Timer")
                textFormat: Text.PlainText
                font.family: Theme.fontStack
                font.pixelSize: Math.max(11, Math.round(Theme.fontSize * 14 / 13))
                color: Theme.textSecondary
            }
            PillTimerText {
                visible: card.hasTimer && card.timer.ended !== true
                timer: card.timer
                ticking: card.ticking && card.hasTimer
                font.family: Theme.fontStack
                font.pixelSize: Math.max(12, Math.round(Theme.fontSize * 17 / 13))
                font.weight: Font.DemiBold
                color: Theme.text
            }
            Item { Layout.fillWidth: true }
            PillKey {
                objectName: "pillTimer5"
                visible: !card.hasTimer
                label: qsTr("5 min")
                onActivated: Pill.startTimer(300, "timer")
            }
            PillKey {
                objectName: "pillTimer15"
                visible: !card.hasTimer
                label: qsTr("15 min")
                onActivated: Pill.startTimer(900, "timer")
            }
            PillKey {
                objectName: "pillTimerFocus"
                visible: !card.hasTimer
                label: qsTr("Focus 25")
                glyph: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9 9h6v6H9z"
                primary: true
                onActivated: Pill.startTimer(1500, "focus")
            }
            PillKey {
                objectName: "pillTimerPause"
                visible: card.hasTimer && card.timer.ended !== true
                label: card.timer.paused === true ? qsTr("Resume") : qsTr("Pause")
                onActivated: card.timer.paused === true ? Pill.resumeTimer() : Pill.pauseTimer()
            }
            PillKey {
                objectName: "pillTimerCancel"
                visible: card.hasTimer
                label: card.timer.ended === true ? qsTr("Dismiss") : qsTr("Cancel")
                onActivated: Pill.cancelTimer()
            }
            PillKey {
                objectName: card.hasMedia ? "" : "pillCardClose"
                visible: !card.hasMedia
                implicitHeight: 26
                bare: true
                name: qsTr("Close")
                glyph: "M7 10l5 5 5-5"
                onActivated: card.closeRequested()
            }
        }
    }
}
