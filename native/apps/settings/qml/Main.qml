// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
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
    palette.window: TaosStyle.ground
    palette.windowText: TaosStyle.text
    palette.text: TaosStyle.text
    palette.base: TaosStyle.surface

    readonly property bool searching: Settings.nav.query.trim().length > 0
    // A phone-width window shows the list of sections OR the page, with a way back, instead of both side by side.
    readonly property bool phone: width < 600
    property bool showList: true
    Connections {
        target: Settings.nav
        function onSectionChanged() { if (win.phone) win.showList = false }
    }

    Shortcut { sequences: [StandardKey.Find]; onActivated: { search.forceActiveFocus(); search.selectAll() } }

    function focusContent() {
        const it = searching ? results : (pageLoader.item ? pageLoader.item : null)
        if (!it) return
        it.forceActiveFocus()
        const n = it.nextItemInFocusChain(true)
        if (n && n !== it && !searching) n.forceActiveFocus()
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ---- sidebar -------------------------------------------------------------------------
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: win.phone ? win.width : 244
            visible: !win.phone || win.showList
            color: TaosStyle.surface
            Rectangle { anchors { right: parent.right; top: parent.top; bottom: parent.bottom } width: 1; color: TaosStyle.hairline }

            ColumnLayout {
                anchors { fill: parent; topMargin: 14; bottomMargin: 10; leftMargin: 12; rightMargin: 13 }
                spacing: 10

                C.TextField {
                    id: search
                    Layout.fillWidth: true
                    Layout.preferredHeight: 32
                    placeholderText: qsTr("Search")
                    text: Settings.nav.query
                    onTextChanged: if (text !== Settings.nav.query) Settings.nav.query = text
                    leftPadding: 32
                    color: TaosStyle.text
                    placeholderTextColor: TaosStyle.textTertiary
                    selectionColor: TaosStyle.selection
                    selectedTextColor: TaosStyle.text
                    font.family: "Inter"
                    font.pixelSize: TaosStyle.bodySize
                    Accessible.name: qsTr("Search settings")
                    Accessible.role: Accessible.EditableText
                    background: Rectangle {
                        radius: 8
                        color: TaosStyle.track
                        border.width: search.activeFocus ? 2 : 1
                        border.color: search.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                        Icon { x: 10; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 14 }
                    }
                    Connections { target: Settings.nav; function onQueryChanged() { if (search.text !== Settings.nav.query) search.text = Settings.nav.query } }
                    Keys.onEscapePressed: { text = ""; list.forceActiveFocus() }
                    Keys.onDownPressed: if (win.searching) results.forceActiveFocus(); else list.forceActiveFocus()
                    Keys.onReturnPressed: if (win.searching) { results.openCurrent(); list.forceActiveFocus() }
                }

                // On a phone the results take the place of the list, right under the search field.
                SearchResults {
                    id: phoneResults
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: win.phone && win.searching
                    query: Settings.nav.query.trim()
                }

                ListView {
                    id: list
                    visible: !(win.phone && win.searching)
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    model: Settings.catalog.sections
                    clip: true
                    spacing: 2
                    keyNavigationEnabled: true
                    activeFocusOnTab: true
                    currentIndex: { for (let i = 0; i < count; ++i) if (Settings.catalog.sections[i].id === Settings.nav.section) return i; return 0 }
                    onCurrentIndexChanged: if (activeFocus && currentIndex >= 0) Settings.nav.navigate(Settings.catalog.sections[currentIndex].id)
                    Accessible.role: Accessible.List
                    Accessible.name: qsTr("Settings sections")
                    Keys.onRightPressed: win.focusContent()
                    Keys.onReturnPressed: win.focusContent()
                    delegate: Item {
                        id: del
                        required property var modelData
                        required property int index
                        readonly property bool current: Settings.nav.section === modelData.id && !win.searching
                        width: ListView.view.width
                        height: 36
                        Accessible.role: Accessible.ListItem
                        Accessible.name: modelData.title
                        Accessible.selected: current
                        Rectangle {
                            anchors.fill: parent; radius: 8
                            color: del.current ? TaosStyle.selection : (hover.hovered ? TaosStyle.raised : "transparent")
                            border.width: del.ListView.isCurrentItem && list.activeFocus ? 2 : 0
                            border.color: TaosStyle.focusRing
                            Behavior on color { ColorAnimation { duration: TaosStyle.reduceMotion ? 0 : 150 } }
                        }
                        RowLayout {
                            anchors { fill: parent; leftMargin: 10; rightMargin: 10 }
                            spacing: 10
                            Icon { name: del.modelData.icon; size: 18; color: del.current ? TaosStyle.accent : TaosStyle.textSecondary }
                            Txt { Layout.fillWidth: true; text: del.modelData.title; wrapMode: Text.NoWrap; elide: Text.ElideRight; font.weight: del.current ? Font.DemiBold : Font.Normal; Accessible.ignored: true }
                        }
                        HoverHandler { id: hover }
                        TapHandler { onTapped: { list.currentIndex = del.index; Settings.nav.navigate(del.modelData.id) } }
                    }
                }
            }
        }

        // ---- content --------------------------------------------------------------------------
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !win.phone || !win.showList

            Rectangle {
                id: backBar
                visible: win.phone
                anchors { left: parent.left; right: parent.right; top: parent.top }
                height: visible ? 44 : 0
                color: TaosStyle.surface
                Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: TaosStyle.hairline }
                Row {
                    anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                    spacing: 6
                    Icon { name: "back"; size: 18; color: TaosStyle.accent; anchors.verticalCenter: parent.verticalCenter }
                    Txt { text: qsTr("Settings"); color: TaosStyle.accent; anchors.verticalCenter: parent.verticalCenter; wrapMode: Text.NoWrap }
                }
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Back to the list of settings")
                Accessible.onPressAction: backTap.tapped(null)
                TapHandler { id: backTap; onTapped: { Settings.nav.query = ""; win.showList = true } }
            }

            Loader {
                id: pageLoader
                anchors { fill: parent; topMargin: backBar.height }
                visible: !win.searching || win.phone
                active: !win.searching || win.phone
                source: Settings.catalog.component(Settings.nav.section)
                focus: false
            }
            Connections { target: pageLoader.item; ignoreUnknownSignals: true; function onLeave() { list.forceActiveFocus() } }
            SearchResults {
                id: results
                anchors { fill: parent; topMargin: backBar.height }
                visible: win.searching && !win.phone
                query: Settings.nav.query.trim()
            }
        }
    }
    onActiveChanged: if (active) Settings.about.refresh()
}
