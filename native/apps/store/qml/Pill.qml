// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// A filter pill (a checkable choice), fully round. The chosen one is filled with the accent.
C.AbstractButton {
    id: pill
    readonly property bool compactWindow: Look.phoneRoom(Window.width)
    readonly property real padX: compactWindow ? Math.max(0, (Look.minHit - (lbl.implicitWidth + Look.storePillPad)) / 2) : 0
    readonly property real padY: compactWindow ? (Look.minHit - Look.storePill) / 2 : 0
    topInset: padY; bottomInset: padY; leftInset: padX; rightInset: padX
    implicitHeight: Look.storePill + 2 * padY
    implicitWidth: lbl.implicitWidth + Look.storePillPad + 2 * padX
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    checkable: true
    Accessible.role: Accessible.RadioButton
    Accessible.name: text
    Accessible.checked: checked
    Keys.onReturnPressed: clicked()
    background: Rectangle {
        radius: height / 2
        color: pill.checked ? Look.accent : pill.hovered ? Qt.tint(Look.control, Look.hover) : Look.control
        border.width: pill.visualFocus ? 2 : 0
        border.color: pill.checked ? Look.text : Look.focusRing
        Behavior on color { ColorAnimation { duration: Look.fast } }
    }
    contentItem: TaosText {
        id: lbl
        text: pill.text
        font.pixelSize: Look.line
        font.weight: Font.DemiBold
        color: pill.checked ? Look.accentText : Look.text
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
}
