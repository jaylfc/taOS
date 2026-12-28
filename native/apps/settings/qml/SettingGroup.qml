// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

// The one group of Settings: a heading, rows on a card with hairlines between them, and a footnote. `plain` draws no
// card. A group that stands for a setting of the catalogue carries its `settingId`, so a deep link finds it.
Item {
    id: g
    property string heading: ""
    property string footnote: ""
    property string settingId: ""
    property bool plain: false
    default property alias rows: col.data
    property alias headControl: headSlot.data
    readonly property bool targeted: settingId.length > 0 && Settings.nav.setting === settingId

    width: parent ? parent.width : 400
    implicitHeight: stack.implicitHeight

    ColumnLayout {
        id: stack
        width: parent.width
        spacing: 8
        RowLayout {
            visible: g.heading.length > 0
            Layout.fillWidth: true
            Layout.leftMargin: g.plain ? 0 : 4
            Layout.rightMargin: g.plain ? 0 : 4
            spacing: 12
            BodyText {
                Layout.fillWidth: true
                text: g.heading
                font.pixelSize: Look.title
                font.weight: Font.DemiBold
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            RowLayout { id: headSlot; spacing: 8 }
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: col.implicitHeight
            visible: col.implicitHeight > 0
            radius: Look.radiusGroup
            color: g.plain ? "transparent" : Look.card
            border.width: g.targeted ? 2 : 0
            border.color: Look.focusRing
            Column { id: col; width: parent.width }
        }
        BodyText {
            visible: text.length > 0
            Layout.fillWidth: true
            Layout.leftMargin: 4
            text: g.footnote
            font.pixelSize: Look.small
            color: Look.textTertiary
        }
    }
}
