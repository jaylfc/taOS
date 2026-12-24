// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Window
import Taos.OverviewDesktop

// A quiet glass pill: hover, pressed and keyboard focus states; Enter or Space activates.
Rectangle {
    id: b
    property string actionId: ""
    property string label: ""
    property string hint: ""
    signal activated()
    objectName: "action-" + actionId
    readonly property real zoom: Math.max(1, Math.min(1.25, Math.min(Window.width / 2560, Window.height / 880)))
    implicitWidth: Math.max(Math.round(96 * Style.spacingFactor * zoom), t.implicitWidth + Math.round(28 * Style.spacingFactor * zoom))
    implicitHeight: Math.round(36 * Style.spacingFactor * zoom)
    radius: Math.min(height / 2, Math.round(12 * Style.radiusScale))
    color: ma.pressed ? Theme.pressed : ma.containsMouse || activeFocus ? Theme.hover : Style.surface
    border.width: activeFocus ? 2 : 1
    border.color: activeFocus ? Style.focusRing : Style.hairline
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: label
    Accessible.description: hint
    Accessible.onPressAction: b.activated()
    Keys.onReturnPressed: b.activated()
    Keys.onEnterPressed: b.activated()
    Keys.onSpacePressed: b.activated()
    Behavior on color { enabled: !Style.reduceMotion; ColorAnimation { duration: 120 } }
    Label { id: t; anchors.centerIn: parent; text: b.label; font.weight: Font.Medium; Accessible.ignored: true }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: b.activated() }
}
