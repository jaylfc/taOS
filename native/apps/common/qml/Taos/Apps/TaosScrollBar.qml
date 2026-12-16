// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// The shared smooth scrollbar of the native apps. `orientationName`: "vertical"
// (default) or "horizontal". The handle is the theme's scrollbar token, rounded
// to the control radius, and eases its colour with the shared motion numbers so
// a flick feels smooth; reduced motion (Look.reduceMotion) snaps instead. The
// handle fades in while the bar is active (Qt's own state) and stays a touch
// more visible while pressed.
C.ScrollBar {
    id: root
    property string orientationName: "vertical"
    orientation: orientationName === "horizontal" ? Qt.Horizontal : Qt.Vertical
    policy: Qt.ScrollBarAsNeeded

    contentItem: Rectangle {
        implicitWidth: 6
        implicitHeight: 6
        radius: Look.radiusControl
        color: Look.scrollbar
        opacity: 0.0
        border.width: 1
        border.color: Look.tint(Look.text, Look.dark ? 0.10 : 0.16)
        Behavior on color { enabled: !Look.reduceMotion; ColorAnimation { duration: Look.fast; easing.type: Look.ease } }
        states: State {
            name: "active"
            when: root.policy === Qt.ScrollBarAlwaysOn || (root.active && root.size < 1.0)
            PropertyChanges { target: root.contentItem; opacity: root.pressed ? 0.85 : 0.7 }
        }
        transitions: Transition {
            enabled: !Look.reduceMotion
            NumberAnimation { properties: "opacity"; duration: Look.fast; easing.type: Look.ease }
        }
    }
}
