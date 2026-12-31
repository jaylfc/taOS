// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0
import Taos.Style 1.0

// The one page frame: a centred column with the page's title and its groups as children. `phase` is "ready",
// "loading", "empty" or "error" (the groups give way to the message, with Try again for an error). Deep links:
// reveal(id) scrolls the row or group with that settingId into view. Escape leaves the page.
// The field being typed in stays in sight when the on-screen keyboard takes a part of the window; so does `question`,
// what a page asks by itself (a pairing code).
FocusScope {
    id: page
    property string sectionId: ""
    property string title: Settings.catalog.sectionTitle(sectionId)
    property string phase: "ready"
    property string message: ""
    property bool canRetry: true
    property Item question: null
    readonly property Item inSight: typedIn(Window.activeFocusItem) || question
    readonly property bool phone: TaosStyle.phoneRoom(Window.width)
    readonly property int gutter: sv.availableWidth < 460 ? 16 : 24
    readonly property int contentWidth: col.width
    default property alias content: col.data
    signal retry()
    signal leave()
    Keys.onEscapePressed: page.leave()

    function find(item, id) {
        for (let i = 0; i < item.children.length; ++i) {
            const c = item.children[i]
            if (c.settingId !== undefined && c.settingId === id)
                return c
            const r = find(c, id)
            if (r) return r
        }
        return null
    }
    function reveal(id) {
        const it = find(col, id)
        if (!it) return
        const p = it.mapToItem(col, 0, 0)
        const fl = sv.contentItem
        fl.contentY = Math.max(0, Math.min(fl.contentHeight - fl.height, p.y - 24))
    }
    function typedIn(item) {   // the text field that has the focus, when it is on this page
        if (!item || item.inputMethodHints === undefined) return null
        for (let p = item; p; p = p.parent)
            if (p === col) return item
        return null
    }
    function keepInSight() {
        const fl = sv.contentItem
        if (!inSight || !inSight.visible || fl.moving) return
        const room = 24, top = inSight.mapToItem(col, 0, 0).y, bottom = top + inSight.height
        let y = Math.max(fl.contentY, bottom + room - fl.height)
        if (top - room < y) y = top - room
        y = Math.max(0, Math.min(fl.contentHeight - fl.height, y))
        if (y !== fl.contentY) fl.contentY = y
    }
    onInSightChanged: keepInSight()
    Connections { target: page.inSight; function onHeightChanged() { page.keepInSight() } }
    Connections {
        target: sv.contentItem   // the visible part (its height follows the window) and what is in it
        function onHeightChanged() { page.keepInSight() }
        function onContentHeightChanged() { page.keepInSight() }
        // On a phone a field in use means the keyboard is open. Elsewhere a page stays where the wheel left it.
        function onMovementEnded() { if (page.phone) page.keepInSight() }
    }
    Connections {
        target: Settings.nav
        function onRevealRequested(id) { page.reveal(id) }
    }
    Component.onCompleted: if (Settings.nav.setting.length) revealLater.start()
    // after the layouts have placed the rows
    Timer { id: revealLater; interval: 50; onTriggered: page.reveal(Settings.nav.setting) }

    C.ScrollView {
        id: sv
        C.ScrollBar.vertical.interactive: page.phone ? false : undefined
        C.ScrollBar.horizontal.interactive: page.phone ? false : undefined
        anchors.fill: parent
        contentWidth: availableWidth
        visible: page.phase === "ready"
        clip: true
        Column {
            id: col
            x: Math.max(page.gutter, (sv.availableWidth - width) / 2)
            y: 0
            width: Math.min(sv.availableWidth - page.gutter * 2, Look.pageWidth)
            topPadding: sv.availableWidth < 460 ? Look.space4 : 44
            bottomPadding: Look.space6
            spacing: Look.space5
            BodyText {
                objectName: "pageTitle"
                width: parent.width
                text: page.title
                font.pixelSize: Look.pageTitle
                font.weight: Font.Bold
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
        }
    }

    // loading: the shape of what comes, a title and a group of rows
    Column {
        objectName: "pageLoading"
        visible: page.phase === "loading"
        x: col.x
        y: Look.space6
        width: col.width
        spacing: Look.space5
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Loading")
        Skeleton { width: 180; height: 26 }
        Rectangle {
            width: parent.width
            height: 180
            radius: Look.radiusGroup
            color: Look.card
            Column {
                x: 18; y: 18
                width: parent.width - 36
                spacing: 24
                Repeater {
                    model: 3
                    Column {
                        spacing: 6
                        Skeleton { width: 140; height: 14 }
                        Skeleton { width: 240; height: 12 }
                    }
                }
            }
        }
    }

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 48, 420)
        visible: page.phase === "error" || page.phase === "empty"
        spacing: 12
        EmptyState {
            Layout.fillWidth: true
            glyph: page.phase === "error" ? "alert" : "info"
            tone: page.phase === "error" ? "danger" : "neutral"
            title: page.title
            detail: page.message
            Accessible.role: page.phase === "error" ? Accessible.AlertMessage : Accessible.StaticText
            Accessible.name: page.message
        }
        PillButton {
            Layout.alignment: Qt.AlignHCenter
            visible: page.phase === "error" && page.canRetry
            big: true
            text: qsTr("Try again")
            onClicked: page.retry()
        }
    }
    onPhaseChanged: if (phase !== "ready") Settings.announce(page, message.length ? message : qsTr("Loading"))
}
