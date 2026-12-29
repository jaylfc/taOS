// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The mouse wheel over the volume item, in every bar layout: one key step per notch (Shift: 1 point; a touchpad adds
// up small movements first). It goes through the same call as the volume keys, so the sound feedback and the
// on-screen level behave the same.
// No hoverEnabled here: WheelHandler has no such property in any Qt release (it is a plain wheel listener). Hover
// feedback comes from the BarItem's own MouseArea (interactive: true).
WheelHandler {
    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
    onWheel: (wheel) => {
        if (wheel.angleDelta.x !== 0) return
        Audio.feedWheel(wheel.angleDelta.y, (wheel.modifiers & Qt.ShiftModifier) !== 0)
        wheel.accepted = true
    }
}
