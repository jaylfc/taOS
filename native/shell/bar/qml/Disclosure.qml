// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Bar

// A chevron that opens and closes a row's details. Enter or Space toggles.
Item {
    id: d
    property bool open: false
    property string accessibleName: ""
    signal toggled()
    width: 24
    height: 24
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: accessibleName
    Accessible.focusable: true
    Accessible.onPressAction: d.toggled()
    Keys.onReturnPressed: d.toggled()
    Keys.onSpacePressed: d.toggled()
    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: tap.pressed ? Theme.pressed : tap.containsMouse || d.activeFocus ? Theme.hover : "transparent"
        border.width: d.activeFocus ? 1.5 : 0
        border.color: Theme.focusRing
    }
    Shape {
        anchors.centerIn: parent
        width: 10; height: 6
        rotation: d.open ? 180 : 0
        Behavior on rotation { enabled: !Theme.reduceMotion; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: Theme.textSecondary; strokeWidth: 1.6; fillColor: "transparent"
            capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
            startX: 1; startY: 1
            PathLine { x: 5; y: 5 }
            PathLine { x: 9; y: 1 }
        }
    }
    MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; onClicked: d.toggled() }
}
