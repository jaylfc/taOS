// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A panel: the theme surface and one hairline. Elevation is declared once.
Rectangle {
    id: root
    property bool strong: false          // stronger panels lift to raised; never falls back to ground
    property bool edgeTop: true          // draws a subtle 1px top inner highlight when true
    radius: Look.radiusCard
    color: strong ? Look.raised : Look.surface
    border.width: 1
    border.color: Look.hairline

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: root.radius      // the straight part of the top edge only: never past a rounded corner
        anchors.rightMargin: root.radius
        anchors.topMargin: 1
        height: 1
        visible: root.edgeTop
        color: Look.tint(Look.text, Look.dark ? 0.08 : 0.18)
    }
}
