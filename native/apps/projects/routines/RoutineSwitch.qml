// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// The enabled switch of a routine, in the shared switch look (as native/apps/settings/qml/Toggle.qml).
// `flipped(bool)` fires only when the person changes it. On a phone the touch target is at least 44 px.
C.Switch {
    id: sw
    property bool narrow: false
    signal flipped(bool on)
    implicitWidth: 44
    implicitHeight: sw.narrow ? 44 : 28
    padding: 0
    leftPadding: 0
    rightPadding: 0
    Accessible.role: Accessible.CheckBox
    onToggled: flipped(checked)
    indicator: Rectangle {
        implicitWidth: 44; implicitHeight: 26
        x: 0; y: (sw.height - height) / 2
        radius: height / 2
        color: !sw.enabled ? Look.disabledFill : sw.checked ? Look.accent : Look.pressed
        border.width: sw.visualFocus ? 2 : 1
        border.color: sw.visualFocus ? Look.focusRing : Look.hairline
        Behavior on color { ColorAnimation { duration: Look.fast } }
        Rectangle {
            y: 3; width: 20; height: 20; radius: 10
            x: sw.checked ? parent.width - width - 3 : 3
            color: sw.checked ? Look.accentText : Look.textSecondary
            Behavior on x { NumberAnimation { duration: Look.fast; easing.type: Easing.OutCubic } }
        }
    }
    contentItem: Item {}
}
