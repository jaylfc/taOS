// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The thick rounded slider of the panels: the fill carries the icon, the number sits at the far end.
// Left and Right move by 5, PageUp and PageDown by 10, Home and End go to the ends; announced as a slider.
// The icon is the default child; give it `color: slider.iconColor`.
Item {
    id: sl
    property int value: 0           // minimum..100, what the device has
    property int minimum: 0
    property string label: ""
    property string valueText: qsTr("%1 %").arg(Math.round(shown))
    property bool dimmed: false     // muted: the fill goes quiet
    default property alias icon: iconSlot.data
    readonly property color iconColor: dimmed ? Theme.text : Theme.accentText
    readonly property bool dragging: area.pressed
    property real dragValue: 0
    readonly property real shown: dragging ? dragValue : value
    signal moved(int value)
    signal released()

    width: 360
    height: 38
    activeFocusOnTab: true

    Accessible.role: Accessible.Slider
    Accessible.name: label
    Accessible.description: valueText
    Accessible.focusable: true
    Accessible.onIncreaseAction: sl.nudge(5)
    Accessible.onDecreaseAction: sl.nudge(-5)

    function clamp(v) { return Math.max(sl.minimum, Math.min(100, Math.round(v))) }
    function set(v) { sl.moved(clamp(v)); sl.released() }
    function nudge(d) { set(sl.value + d) }
    function move(x) { sl.dragValue = clamp(100 * x / Math.max(1, sl.width)); sl.moved(sl.dragValue) }

    Rectangle {
        anchors.fill: parent
        radius: Theme.radius(19)
        color: Theme.track
    }
    Rectangle {
        id: fill
        height: parent.height
        // Never narrower than a circle, so the icon always sits on the fill.
        width: Math.max(height, parent.width * Math.max(0, Math.min(100, sl.shown)) / 100)
        radius: Theme.radius(19)
        color: sl.dimmed ? Theme.hover : Theme.accent
    }
    Item { id: iconSlot; x: 12; anchors.verticalCenter: parent.verticalCenter; width: 18; height: 18 }
    Text {
        id: number
        anchors.right: parent.right; anchors.rightMargin: 14
        anchors.verticalCenter: parent.verticalCenter
        text: sl.valueText
        textFormat: Text.PlainText
        // Under the fill the number takes the fill's ink.
        color: fill.width > number.x + number.width / 2 ? sl.iconColor : Theme.text
        font.family: Theme.fontStack; font.pixelSize: Theme.fontSize + 1; font.weight: Font.DemiBold
        font.features: { "tnum": 1 }
    }
    Rectangle {
        anchors.fill: parent; anchors.margins: -3
        radius: Theme.radius(22)
        color: "transparent"
        border.width: 2; border.color: Theme.focusRing
        visible: sl.activeFocus
    }
    MouseArea {
        id: area
        anchors.fill: parent
        preventStealing: true
        onPressed: function (m) { sl.move(m.x) }
        onPositionChanged: function (m) { if (pressed) sl.move(m.x) }
        onReleased: sl.released()
    }
    Keys.onLeftPressed: nudge(-5)
    Keys.onRightPressed: nudge(5)
    Keys.onPressed: function (e) {
        if (e.key === Qt.Key_Home) { sl.set(sl.minimum); e.accepted = true }
        else if (e.key === Qt.Key_End) { sl.set(100); e.accepted = true }
        else if (e.key === Qt.Key_PageUp) { sl.nudge(10); e.accepted = true }
        else if (e.key === Qt.Key_PageDown) { sl.nudge(-10); e.accepted = true }
    }
}
