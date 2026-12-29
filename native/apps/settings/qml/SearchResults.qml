// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0
import Taos.Settings 1.0

// Search as you type across every setting, in the same rows as a page. Enter opens the first (or the chosen) result.
FocusScope {
    id: res
    property string query: ""
    readonly property var results: Settings.catalog.search(query)
    signal opened()
    function openCurrent() {
        if (list.currentIndex < 0 || list.currentIndex >= results.length) return
        const r = results[list.currentIndex]
        Settings.nav.navigate(r.section, r.kind === "setting" ? r.id : "")
        res.opened()
    }
    onResultsChanged: { list.currentIndex = results.length ? 0 : -1 }

    EmptyState {
        anchors.centerIn: parent
        visible: res.results.length === 0
        width: Math.min(parent.width - 24, 360)
        glyph: "search"
        title: qsTr("Nothing matches \"%1\".").arg(res.query)
    }
    ListView {
        id: list
        anchors.fill: parent
        visible: res.results.length > 0
        model: res.results
        clip: true
        focus: true
        boundsBehavior: Flickable.StopAtBounds
        keyNavigationEnabled: true
        activeFocusOnTab: true
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Search results")
        Keys.onReturnPressed: res.openCurrent()
        Keys.onEnterPressed: res.openCurrent()
        delegate: Item {
            id: d
            required property var modelData
            required property int index
            width: ListView.view.width
            height: 58
            Accessible.role: Accessible.ListItem
            Accessible.name: modelData.title
            Accessible.description: qsTr("in %1").arg(modelData.sectionTitle)
            Accessible.selected: ListView.isCurrentItem
            Rectangle {
                anchors.fill: parent
                color: Look.card
                topLeftRadius: d.index === 0 ? Look.radiusGroup : 0
                topRightRadius: topLeftRadius
                bottomLeftRadius: d.index === res.results.length - 1 ? Look.radiusGroup : 0
                bottomRightRadius: bottomLeftRadius
            }
            Rectangle { visible: d.index > 0; x: 18; width: parent.width - 36; height: 1; color: Look.hairline }
            Rectangle {
                anchors { fill: parent; leftMargin: 6; rightMargin: 6; topMargin: 3; bottomMargin: 3 }
                radius: Look.radiusRow
                color: d.ListView.isCurrentItem ? Look.selection : (hover.hovered ? Look.hover : "transparent")
                border.width: d.ListView.isCurrentItem && list.activeFocus ? 2 : 0
                border.color: Look.focusRing
            }
            Column {
                x: 18
                width: parent.width - 56
                anchors.verticalCenter: parent.verticalCenter
                spacing: 1
                TaosText { width: parent.width; text: d.modelData.title; elide: Text.ElideRight; font.weight: Font.DemiBold }
                TaosText {
                    width: parent.width; elide: Text.ElideRight
                    text: d.modelData.kind === "setting" ? d.modelData.sectionTitle : qsTr("Section")
                    font.pixelSize: Look.line; color: Look.textSecondary
                }
            }
            Glyph { x: parent.width - width - 18; anchors.verticalCenter: parent.verticalCenter; name: "chevron-right"; size: 14; stroke: 2; color: Look.textTertiary }
            HoverHandler { id: hover }
            TapHandler { onTapped: { list.currentIndex = d.index; res.openCurrent() } }
        }
    }
}
