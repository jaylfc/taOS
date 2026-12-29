// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0
import Taos.Settings 1.0

// The sections in their groups. The quiet headers are part of the first row of a group, so the arrow keys go from
// section to section and never stop on a header. On a phone each group is a card of 50 px rows with chevrons.
ListView {
    id: list
    property bool compact: false
    property bool searching: false
    signal chosen()     // a press on a section
    signal entered()    // Right or Return: into the page

    readonly property var sections: Settings.catalog.sections
    readonly property var glyphs: ({ appearance: "palette", display: "monitor", lock: "lock", dock: "dock", notifications: "bell",
                                     desktop: "window", sound: "volume", network: "wifi", controller: "server", apps: "grid",
                                     gpu: "cpu", updates: "refresh", about: "info" })
    function rowOf(id) { for (let i = 0; i < sections.length; ++i) if (sections[i].id === id) return i; return 0 }
    function follow() { const i = rowOf(Settings.nav.section); if (currentIndex !== i) currentIndex = i }
    Component.onCompleted: follow()
    Connections { target: Settings.nav; function onChanged() { list.follow() } }

    model: sections
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    keyNavigationEnabled: true
    activeFocusOnTab: true
    highlightFollowsCurrentItem: true
    highlightMoveDuration: 0
    // the section can change while the list is put away (a deep link, search): show it when the list comes back
    onVisibleChanged: if (visible) Qt.callLater(showCurrent)
    function showCurrent() { if (currentIndex === 0) positionViewAtBeginning(); else positionViewAtIndex(currentIndex, ListView.Contain) }
    onCurrentIndexChanged: if (activeFocus && currentIndex >= 0) Settings.nav.navigate(sections[currentIndex].id)
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Settings sections")
    Keys.onRightPressed: entered()
    Keys.onReturnPressed: entered()

    delegate: Item {
        id: del
        required property var modelData
        required property int index
        readonly property bool current: Settings.nav.section === modelData.id && !list.searching && !list.compact
        readonly property bool first: index === 0 || list.sections[index - 1].groupTitle !== modelData.groupTitle
        readonly property bool last: index === list.sections.length - 1 || list.sections[index + 1].groupTitle !== modelData.groupTitle
        readonly property int head: first && modelData.groupTitle !== "" ? (index === 0 ? 24 : list.compact ? 46 : 34) : 0
        readonly property int rowHeight: list.compact ? 50 : Look.phoneRoom(Window.width) ? Look.minHit : 33
        width: ListView.view.width
        height: head + rowHeight
        Accessible.role: Accessible.ListItem
        Accessible.name: modelData.title
        Accessible.selected: current

        TaosText {
            visible: del.head > 0
            x: list.compact ? 14 : 10
            y: del.head - height - 4
            text: del.modelData.groupTitle
            font.pixelSize: Look.line
            font.weight: Font.DemiBold
            color: Look.textSecondary
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        Item {
            y: del.head
            width: parent.width
            height: del.rowHeight
            // phone: this row's piece of the group's card
            Rectangle {
                visible: list.compact
                anchors.fill: parent
                color: Look.card
                topLeftRadius: del.first ? Look.radiusGroup : 0
                topRightRadius: topLeftRadius
                bottomLeftRadius: del.last ? Look.radiusGroup : 0
                bottomRightRadius: bottomLeftRadius
            }
            Rectangle {
                visible: list.compact && !del.first
                x: 14; width: parent.width - 28; height: 1
                color: Look.hairline
            }
            Rectangle {
                anchors { fill: parent; topMargin: 1; bottomMargin: 1; leftMargin: list.compact ? 4 : 0; rightMargin: list.compact ? 4 : 0 }
                radius: 11
                color: del.current ? Look.selection : (hover.hovered ? Look.hover : "transparent")
                border.width: del.ListView.isCurrentItem && list.activeFocus ? 2 : 0
                border.color: Look.focusRing
                Behavior on color { ColorAnimation { duration: Look.fast } }
            }
            Glyph {
                id: icon
                x: list.compact ? 14 : 10
                anchors.verticalCenter: parent.verticalCenter
                name: list.glyphs[del.modelData.icon] || "puzzle"
                size: list.compact ? 21 : 17
                stroke: 1.9
                color: list.compact || del.current ? Look.accent : Look.textSecondary
            }
            TaosText {
                x: icon.x + icon.width + 12
                width: parent.width - x - (list.compact ? 40 : 10)
                anchors.verticalCenter: parent.verticalCenter
                text: del.modelData.title
                elide: Text.ElideRight
                font.pixelSize: list.compact ? Look.bodyLarge : Look.body
                font.weight: list.compact || del.current ? Font.DemiBold : Font.Normal
            }
            Glyph {
                visible: list.compact
                x: parent.width - width - 14
                anchors.verticalCenter: parent.verticalCenter
                name: "chevron-right"
                size: 17
                stroke: 2
                color: Look.textTertiary
            }
            HoverHandler { id: hover }
            TapHandler { onTapped: { list.currentIndex = del.index; Settings.nav.navigate(del.modelData.id); list.chosen() } }
        }
    }
}
