// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// One key of the keypad: a filled, rounded key as large as its cell. `kind`: digit, function, operator, equals.
C.AbstractButton {
    id: root
    property string kind: "digit"
    property string accessibleName: ""
    readonly property color fill: kind === "equals" ? Look.accent
        : kind === "operator" ? Qt.tint(Look.control, Look.tint(Look.accent, 0.24))
        : kind === "function" ? Qt.tint(Look.control, Look.tint(Look.text, 0.10))
        : Look.control

    implicitWidth: 64
    implicitHeight: Look.minHit
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: accessibleName
    Accessible.onPressAction: clicked()

    background: Rectangle {
        radius: Math.min(height / 2, Look.radiusAsk)
        color: root.down ? Qt.tint(root.fill, Look.tint(Look.ground, 0.22))
             : root.hovered ? Qt.tint(root.fill, Look.hover) : root.fill
        Rectangle {
            anchors.fill: parent; anchors.margins: -3; radius: parent.radius + 3
            color: "transparent"; border.width: 2; border.color: Look.focusRing
            visible: root.visualFocus
        }
    }
    contentItem: TaosText {
        text: root.text
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: Look.pageTitle
        font.weight: Font.Medium
        color: root.kind === "equals" ? Look.accentText : Look.text
        Accessible.ignored: true
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
