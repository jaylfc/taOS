// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.DesktopIcons

// One row of the rich menu (rich-context-menu spec, section 2): icon, label, then on the right a shortcut, the current
// value and a chevron (submenu), or a switch (check row). A disabled row says why under its label. A destructive row
// turns the danger colour only under the pointer or the keyboard.
Item {
    id: row
    required property var menu        // MenuOverlay
    required property var entry       // the row object
    required property int level
    required property int index
    required property var path        // indices leading to this panel
    readonly property string kind: entry.kind || "action"
    readonly property bool separator: kind === "separator"
    readonly property bool hasRows: kind === "submenu"
    readonly property bool enabledRow: entry.enabled !== false
    readonly property bool onCursor: menu.cur.length > level && menu.cur[level] === index
    readonly property bool active: onCursor && (menu.cur.length === level + 1 || menu.cur[level + 1] === -1)
    readonly property bool hot: active || area.containsMouse
    readonly property bool confirming: menu.confirmId !== "" && menu.confirmId === entry.id
    readonly property bool hasReason: !enabledRow && (entry.reason || "") !== ""
    readonly property real unit: Theme.spacingFactor

    width: parent ? parent.width : 0
    height: separator ? Math.round(11 * unit) : Math.round((hasReason ? 44 : 32) * unit)

    Rectangle {
        visible: row.separator
        anchors.verticalCenter: parent.verticalCenter
        x: 10
        width: parent.width - 20
        height: 1
        color: Theme.hairline
    }
    Rectangle {
        id: hoverPlate
        visible: !row.separator && row.hot && (row.enabledRow || row.hasRows)
        anchors.fill: parent
        radius: Theme.radius(7)
        color: row.entry.danger ? Theme.danger : Theme.hover
        opacity: row.entry.danger ? 0.16 : 1
    }
    Rectangle {
        visible: !row.separator && row.active
        anchors.fill: parent
        radius: Theme.radius(7)
        color: "transparent"
        border.width: 1
        border.color: Theme.focusRing
        opacity: 0.55
    }

    readonly property color ink: !enabledRow ? Theme.textTertiary : (entry.danger && hot) || confirming ? Theme.danger : Theme.text

    // the icon slot: the row's glyph, or a tick for a chosen radio row
    Symbol {
        visible: !row.separator && row.kind !== "radio" && (row.entry.icon || "") !== ""
        x: Math.round(10 * row.unit)
        y: Math.round(8 * row.unit)
        width: 16
        height: 16
        name: row.entry.icon || ""
        full: (row.entry.id || "").indexOf("file.open-with:") === 0
        color: row.ink
    }
    Symbol {
        visible: row.kind === "radio" && row.entry.checked === true
        x: Math.round(10 * row.unit)
        y: Math.round(8 * row.unit)
        width: 16
        height: 16
        name: "object-select"
        color: row.ink
    }
    Text {
        id: label
        visible: !row.separator
        x: Math.round(34 * row.unit)
        y: row.hasReason ? Math.round(6 * row.unit) : (Math.round(32 * row.unit) - height) / 2
        width: right.x - x - 8
        elide: Text.ElideRight
        text: row.confirming ? qsTr("Click again to confirm") : (row.entry.text || "")
        color: row.ink
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize
        font.weight: row.entry.kind === "header" ? Font.DemiBold : Font.Normal
    }
    Text {
        visible: row.hasReason
        x: label.x
        y: label.y + label.height + 1
        width: row.width - x - 10
        elide: Text.ElideRight
        text: row.entry.reason || ""
        color: Theme.textTertiary
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize - 2
    }
    Row {
        id: right
        visible: !row.separator
        anchors.right: parent.right
        anchors.rightMargin: Math.round(10 * row.unit)
        y: (Math.round(32 * row.unit) - height) / 2
        spacing: 6
        Text {
            visible: (row.entry.shortcut || "") !== "" && !row.hasRows
            anchors.verticalCenter: parent.verticalCenter
            text: row.entry.shortcut || ""
            color: Theme.textTertiary
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize - 1
        }
        Text {
            visible: (row.entry.detail || "") !== ""
            anchors.verticalCenter: parent.verticalCenter
            text: row.entry.detail || ""
            color: Theme.textSecondary
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize - 1
        }
        MenuGlyph { visible: row.hasRows; anchors.verticalCenter: parent.verticalCenter; color: row.ink }
        Rectangle {   // switch
            visible: row.kind === "check" && row.entry.style === "switch"
            anchors.verticalCenter: parent.verticalCenter
            width: 30
            height: 18
            radius: 9
            color: row.entry.checked ? Theme.accent : Theme.track
            border.width: row.entry.checked ? 0 : 1
            border.color: Theme.hairline
            Rectangle {
                width: 14
                height: 14
                radius: 7
                y: 2
                x: row.entry.checked ? parent.width - width - 2 : 2
                color: row.entry.checked ? Theme.accentText : Theme.textSecondary
                Behavior on x { enabled: !Theme.reduceMotion; NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
            }
        }
    }

    MouseArea {
        id: area
        anchors.fill: parent
        enabled: !row.separator
        hoverEnabled: true
        onEntered: row.menu.hover(row.path, row.index, row.hasRows)
        onClicked: row.menu.activate(row.path, row.index)
    }

    Accessible.role: row.separator ? Accessible.Separator : row.kind === "check" ? Accessible.CheckBox
                   : row.kind === "radio" ? Accessible.RadioButton : Accessible.MenuItem
    Accessible.name: row.entry.text || ""
    Accessible.description: row.hasReason ? row.entry.reason : row.hasRows ? qsTr("Opens a submenu") : (row.entry.shortcut || "")
    Accessible.checkable: row.kind === "check" || row.kind === "radio"
    Accessible.checked: row.entry.checked === true
    Accessible.onPressAction: row.menu.activate(row.path, row.index)
    objectName: "menu-row:" + (row.entry.id || "separator")
}
