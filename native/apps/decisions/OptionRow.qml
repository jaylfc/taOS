// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One answer option: a toggle row (radio for pick-one, checkbox for pick-any).
Rectangle {
    id: root
    property string label: ""
    property string rationale: ""
    property bool recommended: false
    property bool selected: false
    property bool multi: false
    property bool busy: false
    signal toggled()

    implicitHeight: content.implicitHeight + 28
    radius: 20
    color: selected ? Look.selection : hover.hovered && !busy ? Qt.tint(Look.control, Look.hover) : Look.control   // Look.card is the ground it lies on
    border.width: root.activeFocus ? 2 : 0
    border.color: root.activeFocus ? Look.focusRing : "transparent"
    opacity: busy ? 0.6 : 1
    Behavior on color { ColorAnimation { duration: Look.fast } }

    activeFocusOnTab: true
    Accessible.role: multi ? Accessible.CheckBox : Accessible.RadioButton
    Accessible.checkable: true
    Accessible.checked: selected
    Accessible.name: label + (recommended ? ", recommended" : "") + (rationale !== "" ? ". " + rationale : "")
    Accessible.onToggleAction: if (!busy) toggled()
    Accessible.onPressAction: if (!busy) toggled()
    Keys.onSpacePressed: if (!busy) toggled()
    Keys.onReturnPressed: if (!busy) toggled()

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: { root.forceActiveFocus(Qt.MouseFocusReason); if (!root.busy) root.toggled() } }

    RowLayout {
        id: content
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 18; rightMargin: 18 }
        spacing: 14
        Rectangle {                                   // mark
            Layout.alignment: Qt.AlignVCenter
            width: 24; height: 24
            radius: root.multi ? 7 : 12
            color: root.selected ? Look.accent : "transparent"
            border.width: 2
            border.color: root.selected ? Look.accent : Look.textTertiary
            Behavior on color { ColorAnimation { duration: Look.fast } }
            Glyph { anchors.centerIn: parent; name: "check"; size: 13; stroke: 2.4; color: Look.accentText
                    opacity: root.selected ? 1 : 0; scale: root.selected ? 1 : 0.6
                    Behavior on opacity { NumberAnimation { duration: Look.fast } }
                    Behavior on scale { NumberAnimation { duration: Look.fast; easing.type: Easing.OutBack } } }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                TaosText {
                    text: root.label
                    font.pixelSize: Look.bodyLarge
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Layout.maximumWidth: Math.ceil(implicitWidth)   // so "Recommended" stands beside it
                }
                TaosText {
                    visible: root.recommended
                    text: qsTr("Recommended")
                    font.pixelSize: Look.small
                    font.weight: Font.DemiBold
                    color: Look.accent
                }
                Item { Layout.fillWidth: true }
            }
            TaosText {
                visible: root.rationale !== ""
                text: root.rationale
                color: Look.textSecondary
                font.pixelSize: Look.line
                Layout.fillWidth: true
                wrapMode: Text.Wrap
            }
        }
    }
}
