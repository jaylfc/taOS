// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

ColumnLayout {
    id: root
    property var engine: null
    property bool compact: false
    property alias searchText: searchField.text
    property Item listView: results
    spacing: 10

    signal placeChosen(var loc)

    function focusSearch() { searchField.forceActiveFocus() }
    function clearSearch() { searchField.text = ""; if (root.engine) root.engine.search(""); searchField.forceActiveFocus() }
    function focusList() { if (results.count > 0) { results.currentIndex = Math.max(0, results.currentIndex); results.forceActiveFocus() } }

    SearchField {
        id: searchField
        objectName: root.compact ? "searchFieldNarrow" : "searchField"
        Layout.fillWidth: true
        placeholderText: qsTr("Search for a town or city")
        accessibleName: qsTr("Search for a town or city")
        onTextEdited: searchTimer.restart()
        Keys.onDownPressed: (event) => { root.focusList(); event.accepted = true }
        Keys.onReturnPressed: (event) => {
            if (results.count > 0) {
                results.currentIndex = Math.max(0, results.currentIndex)
                const item = results.itemAtIndex(results.currentIndex)
                if (item && item.modelData) root.placeChosen(item.modelData)
            }
            event.accepted = true
        }
        Keys.onEnterPressed: (event) => { searchField.Keys.onReturnPressed(event) }
        onEscaped: { root.clearSearch() }
    }

    TaosText {
        visible: root.engine && root.engine.searching
        text: qsTr("Searching...")
        color: Look.textSecondary
        font.pixelSize: Look.small
    }
    TaosText {
        visible: root.engine && root.engine.searchError.length > 0 && !root.engine.searching
        text: root.engine ? root.engine.searchError : ""
        color: Look.danger
        wrapMode: Text.Wrap
        Layout.fillWidth: true
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
    TaosButton {
        objectName: root.compact ? "searchRetryNarrow" : "searchRetry"
        visible: root.engine && root.engine.searchError.length > 0 && !root.engine.searching
        text: qsTr("Try again")
        accessibleName: qsTr("Try again")
        variant: "ghost"
        onClicked: if (root.engine) root.engine.search(searchField.text)
    }

    TaosText {
        visible: searchField.text.trim().length === 0 && root.engine && root.engine.recent.length > 0
        text: qsTr("Recent places")
        color: Look.textSecondary
        font.pixelSize: Look.small
    }

    ListView {
        id: results
        objectName: root.compact ? "placesListNarrow" : "placesList"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: {
            if (searchField.text.trim().length === 0)
                return root.engine ? root.engine.recent : []
            if (root.engine && root.engine.searchResultsReady && root.engine.searchAnsweredQuery === searchField.text.trim())
                return root.engine.searchResults
            return []
        }
        spacing: 4
        currentIndex: 0
        activeFocusOnTab: true
        keyNavigationEnabled: true
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Places")

        delegate: ListRow {
            required property var modelData
            required property int index
            width: ListView.view.width
            highlighted: ListView.isCurrentItem
            selected: root.engine && root.engine.viewing && root.engine.viewing.latitude === modelData.latitude && root.engine.viewing.longitude === modelData.longitude
            title: root.engine ? root.engine.locationLabel(modelData) : ""
            subtitle: root.engine && root.engine.isHome(modelData) ? qsTr("Home location") : ""
            glyph: "map-pin"
            onClicked: root.placeChosen(modelData)
            Keys.onReturnPressed: root.placeChosen(modelData)
            Keys.onEnterPressed: root.placeChosen(modelData)
        }

        TaosText {
            anchors.centerIn: parent
            visible: results.count === 0 && root.engine && !root.engine.searching && root.engine.searchError.length === 0
                     && (searchField.text.trim().length === 0
                         || (root.engine.searchResultsReady && root.engine.searchAnsweredQuery === searchField.text.trim()))
            width: parent.width - 24
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: searchField.text.trim().length > 0 ? qsTr("No places found.") : qsTr("Search for a town or city to get started.")
            color: Look.textSecondary
        }
    }

    Timer {
        id: searchTimer
        interval: 300
        repeat: false
        onTriggered: if (root.engine) root.engine.search(searchField.text)
    }
}
