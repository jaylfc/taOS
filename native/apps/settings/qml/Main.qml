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
    readonly property bool compact: width < 600
    property bool inDetail: Settings.nav.setting.length > 0 || Settings.nav.section !== "appearance"

    Shortcut {
        sequences: [StandardKey.Find]
        onActivated: {
            if (win.compact) win.inDetail = false
            search.forceActiveFocus()
            search.selectAll()
        }
    }
    Connections {
        target: Settings.nav
        function onRevealRequested() { win.inDetail = true }
    }

    function focusContent() {
        const it = searching ? (win.compact ? compactResults : results) : (pageLoader.item ? pageLoader.item : null)
        if (!it) return
        it.forceActiveFocus()
        const n = it.nextItemInFocusChain(true)
        if (n && n !== it && !searching) n.forceActiveFocus()
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ---- sidebar (or full-width section list in compact phone mode) ----------------------
        Rectangle {
            visible: !win.compact || !win.inDetail
            Layout.fillHeight: true
            Layout.fillWidth: win.compact
            Layout.preferredWidth: win.compact ? -1 : 244
            color: TaosStyle.surface
            Rectangle {
                visible: !win.compact
                anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
                width: 1
                color: TaosStyle.hairline
            }

            ColumnLayout {
                anchors { fill: parent; topMargin: 14; bottomMargin: 10; leftMargin: win.compact ? 16 : 12; rightMargin: win.compact ? 16 : 13 }
                spacing: 10

                Txt {
                    visible: win.compact
                    Layout.fillWidth: true
                    Layout.leftMargin: 4
                    text: qsTr("Settings")
                    font.pixelSize: TaosStyle.titleSize + 6
                    font.weight: Font.DemiBold
                    Accessible.role: Accessible.Heading
                }

                C.TextField {
                    id: search
                    TouchTarget {}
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
                    Keys.onDownPressed: if (win.searching) (win.compact ? compactResults : results).forceActiveFocus(); else list.forceActiveFocus()
                    Keys.onReturnPressed: if (win.searching) { (win.compact ? compactResults : results).openCurrent(); list.forceActiveFocus() }
                }

                ListView {
                    id: list
                    visible: !(win.compact && win.searching)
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
                    Keys.onRightPressed: { if (win.compact) win.inDetail = true; win.focusContent() }
                    Keys.onReturnPressed: { if (win.compact) win.inDetail = true; win.focusContent() }
                    delegate: Item {
                        id: del
                        required property var modelData
                        required property int index
                        readonly property bool current: Settings.nav.section === modelData.id && !win.searching && !win.compact
                        width: ListView.view.width
                        height: win.compact ? 44 : 36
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
                            Icon { visible: win.compact; name: "back"; rotation: 180; size: 14; color: TaosStyle.textTertiary }
                        }
                        HoverHandler { id: hover }
                        TapHandler { onTapped: { list.currentIndex = del.index; Settings.nav.navigate(del.modelData.id); win.inDetail = true } }
                    }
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
        }

        // ---- content --------------------------------------------------------------------------
        ColumnLayout {
            visible: !win.compact || win.inDetail
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Rectangle {
                visible: win.compact && win.inDetail && !win.searching
                Layout.fillWidth: true
                Layout.preferredHeight: 44
                color: TaosStyle.surface
                Rectangle {
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                    height: 1
                    color: TaosStyle.hairline
                }
                C.AbstractButton {
                    id: backBtn
                    TouchTarget {}
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    implicitHeight: 34
                    implicitWidth: backRow.implicitWidth + 16
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: qsTr("Back to Settings")
                    onClicked: { win.inDetail = false; list.forceActiveFocus() }
                    background: Rectangle {
                        radius: 7
                        color: backBtn.down ? TaosStyle.selection : (backBtn.hovered ? TaosStyle.raised : "transparent")
                        border.width: backBtn.visualFocus ? 2 : 0
                        border.color: TaosStyle.focusRing
                    }
                    contentItem: RowLayout {
                        id: backRow
                        spacing: 4
                        Icon { name: "back"; size: 16; color: TaosStyle.accent }
                        Txt { text: qsTr("Settings"); color: TaosStyle.accent; font.weight: Font.Medium; wrapMode: Text.NoWrap; Accessible.ignored: true }
                    }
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
                    visible: !win.compact && win.searching
                    query: visible ? Settings.nav.query.trim() : ""
                    onOpened: win.inDetail = true
                }
            }
        }
    }
    onActiveChanged: if (active) Settings.about.refresh()
}
