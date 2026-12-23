// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// A filter pill (a checkable choice). One accent colour marks the selected one.
C.AbstractButton {
    id: pill
    readonly property bool compactWindow: Look.phoneRoom(Window.width)
    readonly property real padX: compactWindow ? Math.max(0, (Look.minHit - (lbl.implicitWidth + 22)) / 2) : 0
    readonly property real padY: compactWindow ? (Look.minHit - 26) / 2 : 0
    topInset: padY; bottomInset: padY; leftInset: padX; rightInset: padX
    implicitHeight: 26 + 2 * padY
    implicitWidth: lbl.implicitWidth + 22 + 2 * padX
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    checkable: true
    Accessible.role: Accessible.RadioButton
    Accessible.name: text
    Accessible.checked: checked
    background: Rectangle {
        radius: 13
        color: pill.checked ? Look.selection : pill.hovered ? Look.hover : Look.field
        border.width: pill.visualFocus ? 2 : 1
        border.color: pill.visualFocus ? Look.focusRing : pill.checked ? Look.tint(Look.accent, 0.5) : Look.hairline
        Behavior on color { ColorAnimation { duration: Look.fast } }
    }
    contentItem: TaosText {
        id: lbl
        text: pill.text
        font.pixelSize: Look.small
        font.weight: pill.checked ? Font.DemiBold : Font.Normal
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
}
