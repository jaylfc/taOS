// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0
import Taos.Style 1.0

// A drop-down. `accessibleName` is spoken with the current choice.
C.ComboBox {
    id: root
    TouchTarget {}
    property string accessibleName: ""
    property bool invalid: false
    property bool pill: false      // the new look: fully round on the quiet control fill
    implicitHeight: 32
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    font.family: Look.family
    font.pixelSize: Look.body
    Accessible.name: accessibleName
    Accessible.role: Accessible.ComboBox
    background: Rectangle {
        radius: root.pill ? height / 2 : Look.radiusControl
        color: root.pill ? (root.hovered ? Qt.tint(Look.control, Look.hover) : Look.control) : root.hovered ? Look.hover : Look.field
        border.width: root.visualFocus || root.popup.visible ? 2 : root.pill ? 0 : 1
        border.color: root.invalid ? Look.danger : root.visualFocus || root.popup.visible ? Look.focusRing : Look.hairline
    }
    contentItem: TaosText {
        leftPadding: root.pill ? 16 : 10; rightPadding: root.pill ? 32 : 28
        verticalAlignment: Text.AlignVCenter
        text: root.displayText
        elide: Text.ElideRight
        color: root.currentIndex < 0 || root.currentValue === "" ? Look.textTertiary : Look.text
    }
    indicator: Glyph { x: root.width - width - 10; y: (root.height - height) / 2; name: "chevron-down"; size: 13; stroke: 2 }
    delegate: C.ItemDelegate {
        id: entry
        // Declared as Qt's own delegate does: the view then hands this row its own `model`, with the role of a list of
        // objects on it. Undeclared, `model[textRole]` found nothing for such a list and the rows came out blank.
        required property var model
        required property int index
        readonly property string choice: String(root.textRole.length ? model[root.textRole] : model.modelData)
        width: root.width - 8
        height: Look.phoneRoom(root.Window.width) ? Look.minHit : 30
        highlighted: root.highlightedIndex === index
        Accessible.name: choice
        contentItem: TaosText {
            text: entry.choice
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle { radius: 6; color: entry.highlighted ? Look.selection : "transparent" }
    }
    popup: C.Popup {
        y: root.height + 4
        width: root.width
        padding: 4
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 240)
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
        }
        background: Rectangle { radius: 10; color: Look.raised; border.width: 1; border.color: Look.glassStroke }
    }
}
