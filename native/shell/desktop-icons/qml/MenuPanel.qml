// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.DesktopIcons

// One level of the menu: the raised panel with its rows, and the open submenu beside the row that opened it (flipped to
// the other side at the output's edge). The cursor lives in the overlay (`menu.cur`), so keys and pointer agree.
Item {
    id: panel
    property var menu: null
    property var rows: []
    property var path: []
    readonly property int level: path.length
    property real absX: 0
    property real absY: 0
    readonly property real unit: Theme.spacingFactor
    width: Math.round((level === 0 ? 264 : 220) * unit)
    height: col.implicitHeight + 2 * pad
    readonly property int pad: Math.round(6 * unit)

    Rectangle {
        id: shadowSource
        anchors.fill: parent
        radius: Theme.radius(12)
        color: Theme.raised
        visible: false
        layer.enabled: true
    }
    MultiEffect {
        anchors.fill: shadowSource
        source: shadowSource
        autoPaddingEnabled: true
        shadowEnabled: Theme.shadowStrength > 0
        shadowColor: Theme.shadow
        shadowOpacity: Math.min(1, (Theme.dark ? 0.5 : 0.22) * Theme.shadowStrength)
        shadowBlur: 1.0
        shadowVerticalOffset: 10
    }
    Rectangle {
        anchors.fill: parent
        radius: Theme.radius(12)
        color: Theme.raised
        border.width: 1
        border.color: Theme.glassStroke
    }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; Accessible.ignored: true }

    Column {
        id: col
        x: panel.pad
        y: panel.pad
        width: panel.width - 2 * panel.pad
        Repeater {
            model: panel.rows
            delegate: Item {
                id: slot
                required property int index
                required property var modelData
                width: col.width
                height: r.height
                MenuRow {
                    id: r
                    menu: panel.menu
                    entry: slot.modelData
                    level: panel.level
                    index: slot.index
                    path: panel.path
                }
                Loader {
                    id: sub
                    active: r.hasRows && panel.menu.cur.length > panel.level + 1 && panel.menu.cur[panel.level] === slot.index
                    source: "MenuPanel.qml"
                    onLoaded: {
                        const c = item
                        c.menu = panel.menu
                        c.rows = Qt.binding(() => slot.modelData.rows)
                        c.path = panel.path.concat([slot.index])
                        const rowAbsY = () => panel.absY + col.y + slot.y
                        const flip = () => panel.absX + panel.width + c.width + 8 > panel.menu.width
                        c.x = Qt.binding(() => flip() ? -c.width - panel.pad + 2 : panel.width - panel.pad - 2)
                        c.y = Qt.binding(() => Math.max(8 - rowAbsY(), Math.min(-panel.pad, panel.menu.height - 8 - c.height - rowAbsY())))
                        c.absX = Qt.binding(() => panel.absX + c.x + panel.pad)
                        c.absY = Qt.binding(() => rowAbsY() + c.y)
                    }
                }
            }
        }
    }
    Accessible.role: Accessible.PopupMenu
    Accessible.name: level === 0 ? qsTr("Desktop menu") : qsTr("Submenu")
}
