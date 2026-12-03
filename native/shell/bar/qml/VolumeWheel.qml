// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The mouse wheel over the volume item changes the volume by one key step per notch (a touchpad adds up small
// movements first). It goes through the same call as the volume keys, so the sound feedback and the on-screen
// level behave the same.
WheelHandler {
    id: wheel
    property real carry: 0
    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
    onWheel: (event) => {
        carry += event.angleDelta.y
        while (Math.abs(carry) >= 120) {
            Audio.stepVolume(carry > 0 ? Audio.step : -Audio.step)
            carry += carry > 0 ? -120 : 120
        }
    }
}
