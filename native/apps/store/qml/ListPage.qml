// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A section of the catalogue: a title, category chips and the entries as rows in as many columns as fit. "Show more"
// reveals the rest in steps. Apps and the search go on with the programs of Flathub and Debian: there the next rows
// come by themselves when the end is near.
Item {
    id: page
    StableModel { id: chipsStable; source: page.chips }
    property var engine
    property string section: "apps"
    property string title: ""
    property string blurb: ""
    property string query: ""
    property string chip: "all"
    property int step: 48
    property int limit: step
    signal openDetail(string id)
    signal addWebsite()
    readonly property var chips: visible && engine.revision >= 0 ? engine.chips(section) : []
    readonly property var rows: visible && engine.revision >= 0 ? engine.list(section, query, chip) : []
    readonly property bool phone: width < Look.storeHeroSplit
    readonly property real gutter: phone ? Look.storeGutterPhone : Look.storeGutter
    readonly property bool appsPage: section === "apps"
    // both pages show the same search; only the one that is seen asks
    readonly property var sys: visible && (appsPage || section === "search") ? engine.systemApps : null
    readonly property int sysCount: sys && sys.usable && rows.length <= limit ? sys.count : 0
    readonly property bool sysMore: sys !== null && sys.usable && (rows.length > limit || sys.hasMore)
    readonly property Flickable flick: scroll.contentItem
    property real place: 0   // a page opened from here and closed again: the list stands where it stood
    onSectionChanged: { chip = "all"; fromTop() }
    onChipChanged: fromTop()
    onQueryChanged: fromTop()
    onSysChanged: tellSys()
    property real back: -1   // the place to return to, until the list is long enough again
    onVisibleChanged: { back = visible && place > 0 ? place : -1; if (back >= 0) { Qt.callLater(goBack); giveUp.restart() } }
    function goBack() {
        if (back < 0 || flick.contentHeight - flick.height < back) return
        flick.contentY = back
        back = -1
    }
    Timer { id: giveUp; interval: 1500; onTriggered: if (page.back >= 0) { page.back = -1; page.flick.contentY = Math.max(0, page.flick.contentHeight - page.flick.height) } }
    function fromTop() { limit = step; place = 0; back = -1; flick.contentY = 0; tellSys() }
    function tellSys() { if (sys) { sys.query = query; sys.category = appsPage ? chip : "" } }
    readonly property bool nearEnd: sysMore && flick.contentHeight - flick.contentY - flick.height < flick.height
    onNearEndChanged: Qt.callLater(goOn)
    onSysCountChanged: Qt.callLater(goOn)
    onLimitChanged: Qt.callLater(goOn)
    function goOn() {
        if (!nearEnd) return
        if (rows.length > limit) limit += step
        else sys.more()
    }
    Connections {
        target: page.flick
        function onContentYChanged() { if (page.visible && page.back < 0) page.place = page.flick.contentY }
        function onContentHeightChanged() { Qt.callLater(page.goBack) }
        function onMovementStarted() { page.back = -1 }
    }

    C.ScrollView {
        id: scroll
        C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
        C.ScrollBar.horizontal.interactive: Look.phoneRoom(Window.width) ? false : undefined
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            width: Math.min(scroll.availableWidth - page.gutter * 2, Look.contentMax - 2 * Look.storeCellPad)
            x: Math.max(page.gutter, (scroll.availableWidth - width) / 2)
            spacing: Look.space4

            ColumnLayout {
                Layout.fillWidth: true; Layout.topMargin: Window.width < Look.storeNarrow ? Look.space2 : Look.storeTop
                spacing: Look.space2
                RowLayout {
                    spacing: Look.space2
                    Layout.fillWidth: true
                    TaosText { text: page.title; font.pixelSize: Look.pageTitle; font.weight: Font.Bold
                               Layout.maximumWidth: page.width - 2 * page.gutter - Look.storeCountRoom; elide: Text.ElideRight   // room for the count
                               Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
                    TaosText {
                        readonly property int all: page.rows.length + page.sysCount
                        visible: all > 0
                        readonly property string words: page.sysMore ? qsTr("%1 and more").arg(all) : qsTr("%1 shown").arg(all)
                        text: page.phone && page.sysMore ? qsTr("%1+").arg(all) : words   // the button beside it needs the room
                        Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: words
                        color: Look.textSecondary; font.pixelSize: Look.body; font.features: { "tnum": 1 }
                        Layout.alignment: Qt.AlignBottom; Layout.bottomMargin: 3
                    }
                    Item { Layout.fillWidth: true }
                    TaosButton {
                        visible: page.appsPage
                        objectName: "addWebsiteButton"
                        text: qsTr("Add website")
                        glyph: "plus"
                        variant: "primary"
                        accessibleName: qsTr("Add any website as a web app")
                        Layout.alignment: Qt.AlignBottom
                        onClicked: page.addWebsite()
                    }
                }
                TaosText {
                    visible: page.blurb !== ""
                    Layout.fillWidth: true; text: page.blurb; wrapMode: Text.Wrap
                    color: Look.textSecondary; font.pixelSize: Look.body
                }
                Flow {
                    Layout.fillWidth: true; Layout.topMargin: Look.space1
                    spacing: Look.space2
                    visible: page.chips.length > 2   // "All" and one other are the same
                    Repeater {
                        model: chipsStable.value
                        delegate: Pill {
                            required property var modelData
                            text: modelData.count === undefined ? modelData.label : modelData.label + "  " + modelData.count
                            checked: page.chip === modelData.id
                            onClicked: page.chip = modelData.id
                        }
                    }
                }
            }

            NoBrowserBanner { web: page.engine.webapps; Layout.fillWidth: true; visible: page.appsPage && web && !web.browserAvailable }
            WebAppInstances { visible: page.appsPage && mine.length > 0; engine: page.engine; query: page.query; Layout.fillWidth: true }

            CompactGrid {
                visible: page.rows.length > 0
                objectName: "list-" + page.section
                Layout.fillWidth: true; Layout.preferredHeight: visible ? implicitHeight : 0
                engine: page.engine; showSource: page.appsPage || page.section === "search"; items: visible ? page.rows : []; maxItems: page.limit; tag: "row"
                onOpenDetail: (id) => page.openDetail(id)
            }
            PillButton {
                visible: page.rows.length > page.limit && !page.sysMore
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Show %1 more").arg(Math.min(page.step, page.rows.length - page.limit))
                big: true
                onClicked: page.limit += page.step
            }

            SystemAppsList {
                id: sysList
                objectName: "system-apps-" + page.section
                visible: page.sysCount > 0
                Layout.fillWidth: true; Layout.preferredHeight: visible ? implicitHeight : 0
                Layout.topMargin: page.rows.length > 0 ? -Look.space4 : 0   // one list with the rows above
                engine: page.engine; apps: visible ? page.sys : null; flick: page.flick; startY: y
                onOpenDetail: (id) => page.openDetail(id)
            }
            RowLayout {
                objectName: "systemAppsNotice"
                readonly property bool preparing: page.sys !== null && page.sys.preparing && !page.sys.usable
                visible: preparing || (page.sys !== null && page.sys.notice !== "")
                Layout.fillWidth: true
                spacing: Look.space3
                TaosText {
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    text: parent.preparing ? qsTr("Getting the list of apps from Flathub and Debian. The first time this takes a moment.")
                                           : page.sys ? page.sys.notice : ""
                    color: Look.textSecondary; font.pixelSize: Look.body
                    Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
                }
                PillButton {
                    objectName: "systemAppsRetry"
                    visible: !parent.preparing
                    text: qsTr("Try again"); big: true
                    onClicked: page.sys.retry()
                }
            }

            // loading, in the shape of the page
            ColumnLayout {
                visible: page.rows.length === 0 && page.sysCount === 0 && page.engine.loading
                Layout.fillWidth: true
                spacing: Look.space5 - 2
                Repeater {
                    model: 6
                    delegate: RowLayout {
                        Layout.fillWidth: true; spacing: Look.storeIconGap
                        Skeleton { Layout.preferredWidth: Look.storeRowIcon; Layout.preferredHeight: Look.storeRowIcon; radius: Look.radius12 }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: Look.space2
                            Skeleton { Layout.preferredWidth: Look.storeSkelName; Layout.preferredHeight: Look.storeSkelNameHeight }
                            Skeleton { Layout.preferredWidth: Look.storeSkelLine; Layout.preferredHeight: Look.storeSkelLineHeight }
                        }
                    }
                }
            }
            EmptyState {
                visible: page.rows.length === 0 && page.sysCount === 0 && !page.engine.loading && !(page.sys && page.sys.usable && page.sys.busy)
                Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 60
                glyph: "inbox"
                title: page.query !== "" ? qsTr("Nothing matches") : qsTr("Nothing here")
                detail: page.query !== "" ? qsTr("No item here matches “%1”. Try fewer words.").arg(page.query)
                        : page.section === "updates" ? qsTr("Everything installed is up to date.")
                        : page.engine.errorText !== "" ? page.engine.errorText
                        : qsTr("This section is empty. Try again once the controller has answered.")
            }
            Item { Layout.preferredHeight: Look.space5 }
        }
    }
}
