// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0
import Taos.Style 1.0

// An on and off switch, 46 by 28. `label` is what a screen reader says; `flipped(on)` fires only when the person
// changes it, with what they asked for. The switch itself shows what `checked` is bound to: it moves when what is
// stored does, so a refused change never shows.
C.Switch {
    id: root
    TouchTarget {}
    property string label: ""
    signal flipped(bool on)
    implicitWidth: 46
    implicitHeight: 28
    padding: 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: label
    Accessible.role: Accessible.CheckBox
    // the tap has moved it already: put it back (toggle() leaves the owner's binding in place), then ask
    onToggled: { const want = checked; toggle(); flipped(want) }
    indicator: Rectangle {
        implicitWidth: 46; implicitHeight: 28
        y: (root.height - height) / 2
        radius: height / 2
        color: root.checked ? Look.accent : Look.control
        opacity: root.enabled ? 1 : 0.5
        border.width: 1
        border.color: root.checked ? Look.accent : Look.textTertiary
        Behavior on color { ColorAnimation { duration: Look.base } }
        Rectangle {
            y: 4; width: 20; height: 20; radius: 10
            x: root.checked ? parent.width - width - 4 : 4
            color: root.checked ? Look.accentText : Look.textTertiary
            Behavior on x { NumberAnimation { duration: Look.base; easing.type: Look.ease } }
        }
        Rectangle {
            anchors.fill: parent; anchors.margins: -3; radius: height / 2
            color: "transparent"; border.width: 2; border.color: Look.focusRing
            visible: root.visualFocus
        }
    }
    contentItem: Item {}
    HoverHandler { cursorShape: Qt.PointingHandCursor; enabled: root.enabled }
}
