// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0
import Taos.Style 1.0

// A single-line field. `accessibleName` is what a screen reader says.
C.TextField {
    id: root
    TouchTarget {}
    property string accessibleName: placeholderText
    property bool pill: false      // the new look: fully round on the quiet control fill
    property bool invalid: false   // what is in it was refused: the edge says so, beside the words the form gives
    implicitHeight: 32
    font.family: Look.family
    font.pixelSize: Look.body
    color: Look.text
    placeholderTextColor: Look.textTertiary
    selectionColor: Look.selection
    selectedTextColor: Look.text
    leftPadding: 10; rightPadding: 10
    verticalAlignment: TextInput.AlignVCenter
    Accessible.name: accessibleName
    Accessible.role: Accessible.EditableText
    background: Rectangle {
        radius: root.pill ? height / 2 : Look.radiusControl
        color: root.pill ? Look.control : Look.field
        border.width: root.activeFocus || root.invalid ? 2 : root.pill ? 0 : 1
        border.color: root.invalid ? Look.danger : root.activeFocus ? Look.focusRing : Look.hairline
        Behavior on border.color { ColorAnimation { duration: Look.fast } }
    }
}
