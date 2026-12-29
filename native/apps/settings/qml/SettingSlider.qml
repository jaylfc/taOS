// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// A slider, 0 to 100 unless `from`/`to` say otherwise. `changedByPerson(v)` fires only when the person drags or uses
// the keys; `released(v)` once when they let go.
C.Slider {
    id: s
    TouchTarget {}
    property string label: ""
    signal changedByPerson(int value)
    signal released(int value)
    from: 0; to: 100; stepSize: 1
    implicitWidth: 220
    implicitHeight: 28
    Layout.fillWidth: !!parent && parent.stackedRow === true
    Accessible.name: label
    Accessible.role: Accessible.Slider
    onMoved: changedByPerson(Math.round(value))
    onPressedChanged: if (!pressed) released(Math.round(value))
    Accessible.onIncreaseAction: { increase(); changedByPerson(Math.round(value)); released(Math.round(value)) }
    Accessible.onDecreaseAction: { decrease(); changedByPerson(Math.round(value)); released(Math.round(value)) }
    background: Rectangle {
        x: s.leftPadding; y: s.topPadding + s.availableHeight / 2 - height / 2
        width: s.availableWidth; height: 6; radius: 3
        color: Look.control
        Rectangle { width: s.visualPosition * parent.width; height: parent.height; radius: 3; color: Look.accent }
    }
    handle: Rectangle {
        x: s.leftPadding + s.visualPosition * (s.availableWidth - width)
        y: s.topPadding + s.availableHeight / 2 - height / 2
        width: 20; height: 20; radius: 10
        color: Look.accent
        border.width: s.visualFocus ? 3 : 0
        border.color: Look.focusRing
    }
}
