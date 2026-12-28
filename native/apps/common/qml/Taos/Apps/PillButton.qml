// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The rounded action of a card and a hero ("Get", "Open", "Preview"). `variant`: tint (the quiet default) |
// primary (the accent) | outline. Hover, press and keyboard focus are all visible; press eases a little.
// `big` is the new look: 36 px, 44 on a phone, on the quiet control fill. Without it the pill is as it was.
// `danger` writes the words and glyph in the danger colour, for an action that takes something away.
C.Button {
    id: root
    TouchTarget {}
    property string variant: "tint"
    property string glyph: ""
    property string accessibleName: ""
    property bool compact: false
    property bool big: false
    property bool danger: false
    implicitHeight: big ? (Look.phoneRoom(Window.width) ? Look.minHit : 36) : compact ? 28 : 34
    implicitWidth: Math.max(compact ? 56 : 72, row.implicitWidth + (compact ? 24 : big && glyph !== "" ? 28 : big ? 30 : 32))
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: accessibleName !== "" ? accessibleName : (text !== "" ? text : glyph)
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    scale: down ? 0.97 : 1
    Behavior on scale { NumberAnimation { duration: Look.fast; easing.type: Look.ease } }

    readonly property bool solid: variant === "primary"
    readonly property color ink: !enabled ? Look.disabledText : solid ? Look.accentText : danger ? Look.danger : Look.text
    background: Rectangle {
        radius: height / 2
        color: !root.enabled ? (root.variant === "outline" ? "transparent" : Look.disabledFill)
             : root.solid ? (root.down ? Look.tint(Look.accent, 0.78) : root.hovered ? Look.tint(Look.accent, 0.90) : Look.accent)
             : root.variant === "outline" ? (root.down ? Look.pressed : root.hovered ? Look.hover : "transparent")
             : root.big ? (root.down ? Qt.tint(Look.control, Look.pressed) : root.hovered ? Qt.tint(Look.control, Look.hover) : Look.control)
             : Look.tint(Look.text, root.down ? 0.20 : root.hovered ? 0.16 : 0.10)
        border.width: root.variant === "outline" ? 1 : 0
        border.color: Look.tint(Look.text, 0.28)
        Behavior on color { ColorAnimation { duration: Look.fast } }
        Rectangle {
            anchors.fill: parent; anchors.margins: -3; radius: height / 2
            color: "transparent"; border.width: 2; border.color: Look.focusRing
            visible: root.visualFocus
        }
    }
    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        RowLayout {
            id: row
            anchors.centerIn: parent
            spacing: root.big ? 7 : 6
            Glyph { visible: root.glyph !== ""; name: root.glyph; size: root.big ? 15 : root.compact ? 12 : 14; stroke: root.big ? 2 : 2.2
                    color: root.ink; Layout.alignment: Qt.AlignVCenter }
            TaosText {
                visible: root.text !== ""
                text: root.text
                font.pixelSize: root.big ? Look.line : root.compact ? Look.small : Look.bodyMedium
                font.weight: Font.DemiBold
                color: root.ink
                Layout.alignment: Qt.AlignVCenter
            }
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
