// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0
import Taos.Settings 1.0
import Taos.Style 1.0

// Settings: the system control panel. A face over the engines (theme, display, window, dock, audio, network); it
// keeps no state of its own except where it is (section, search text).
TaosWindow {
    id: win
    width: 900
    height: 640
    minimumWidth: 360
    minimumHeight: 440
    title: qsTr("Settings")
    objectName: "settingsWindow"
    palette.window: Look.ground
    palette.windowText: Look.text
    palette.text: Look.text
    palette.base: Look.surface

    readonly property bool searching: Settings.nav.query.trim().length > 0
    readonly property bool compact: width < 600
    property bool inDetail: Settings.nav.setting.length > 0 || Settings.nav.section !== "appearance"

    Shortcut {
        sequences: [StandardKey.Find]
        onActivated: {
            if (win.compact) win.inDetail = false
            side.searchItem.forceActiveFocus()
            side.searchItem.selectAll()
        }
    }
    Connections {
        target: Settings.nav
        function onRevealRequested() { win.inDetail = true }
        function onQueryChanged() { if (side.query !== Settings.nav.query) side.query = Settings.nav.query }
    }

    function currentResults() { return win.compact ? compactResults : results }
    function focusContent() {
        const it = searching ? currentResults() : (pageLoader.item ? pageLoader.item : null)
        if (!it) return
        it.forceActiveFocus()
        const n = it.nextItemInFocusChain(true)
        if (n && n !== it && !searching) n.forceActiveFocus()
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ---- sidebar (or full-width section list in compact phone mode) ----------------------
        SideList {
            id: side
            visible: !win.compact || !win.inDetail
            Layout.fillHeight: true
            Layout.fillWidth: win.compact
            Layout.preferredWidth: win.compact ? -1 : Look.sideNarrow
            title: qsTr("Settings")
            searchName: qsTr("Search settings")
            color: win.compact ? Look.ground : Look.surface
            onQueryChanged: if (query !== Settings.nav.query) Settings.nav.query = query
            Component.onCompleted: query = Settings.nav.query
            // Down from the search box goes into what it shows
            Keys.onDownPressed: if (win.searching) win.currentResults().forceActiveFocus(); else list.forceActiveFocus()
            Connections {
                target: side.searchItem
                function onAccepted() { if (win.searching) { win.currentResults().openCurrent(); list.forceActiveFocus() } }
                function onEscaped() { list.forceActiveFocus() }
            }

            SectionList {
                id: list
                objectName: "sectionList"
                visible: !(win.compact && win.searching)
                Layout.fillWidth: true
                Layout.fillHeight: true
                compact: win.compact
                searching: win.searching
                onChosen: win.inDetail = true
                onEntered: { if (win.compact) win.inDetail = true; win.focusContent() }
            }
            SearchResults {
                id: compactResults
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: win.compact && win.searching
                query: visible ? Settings.nav.query.trim() : ""
                onOpened: win.inDetail = true
            }
        }
        Rectangle {
            visible: !win.compact
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            color: Look.hairline
        }

        // ---- content --------------------------------------------------------------------------
        ColumnLayout {
            visible: !win.compact || win.inDetail
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Item {
                visible: win.compact && win.inDetail && !win.searching
                Layout.fillWidth: true
                Layout.preferredHeight: 52
                PillButton {
                    anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                    big: true
                    glyph: "chevron-left"
                    text: qsTr("Settings")
                    accessibleName: qsTr("Back to Settings")
                    onClicked: { win.inDetail = false; list.forceActiveFocus() }
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                Loader {
                    id: pageLoader
                    anchors.fill: parent
                    visible: !win.searching
                    active: !win.searching
                    source: Settings.catalog.component(Settings.nav.section)
                    focus: false
                }
                Connections {
                    target: pageLoader.item
                    ignoreUnknownSignals: true
                    function onLeave() {
                        if (win.compact) win.inDetail = false
                        list.forceActiveFocus()
                    }
                }
                SearchResults {
                    id: results
                    anchors.fill: parent
                    anchors.leftMargin: Math.max(24, (parent.width - Look.pageWidth) / 2)
                    anchors.rightMargin: anchors.leftMargin
                    anchors.topMargin: 44
                    visible: !win.compact && win.searching
                    query: visible ? Settings.nav.query.trim() : ""
                    onOpened: win.inDetail = true
                }
            }
        }
    }
    onActiveChanged: if (active) Settings.about.refresh()
}
