// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Notifications: the inbox of server notifications. A thin face over the
// NotificationFeed engine (the same store the bar's bell reads): everything it
// shows is the controller's state, fetched through the foundation client and
// kept current by the shared event stream.
TaosWindow {
    id: win
    width: 1000
    height: 800
    minimumWidth: 360
    minimumHeight: 460
    title: qsTr("Notifications")
    objectName: "notificationsWindow"

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    property bool closingForClear: false
    property alias feed: feed
    readonly property bool filterMenuOpen: filterMenu.visible
    readonly property var filterMenuContent: filterMenu.contentItem
    readonly property int filterMenuCurrent: filterMenu.menuCurrent
    readonly property var filterMenuTexts: filterMenu.lineTexts
    readonly property string filterMenuFirstIds: filterMenu.firstLineIds
    readonly property bool filterMenuEnabled: feed.unreadCount > 0
    property string toastText: ""
    property bool toastIsError: false
    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    NotificationFeed {
        id: feed
        objectName: "feed"
        running: win.signedIn
        onActionFailed: (text) => win.showToast(text, true)
        onOpenAppRequested: (appId, props) => win.showToast(qsTr("Opening %1").arg(appId.replace("my.taos.", "")), false)
    }

    Timer {
        id: closeForClearTimer
        interval: 3000
        repeat: false
        running: false
        onTriggered: finishClose()
    }
    Connections {
        target: feed
        function onClearFinished() {
            if (closingForClear) {
                finishClose()
            }
        }
    }

    // The window is already hidden here, and closing a hidden window does not end the program.
    function finishClose() {
        closingForClear = false
        closeForClearTimer.stop()
        win.close()
        Qt.quit()
    }

    onClosing: (close) => {
        if (closingForClear) {
            close.accepted = false
        } else if (feed.clearPending > 0) {
            close.accepted = false
            closingForClear = true
            visible = false
            closeForClearTimer.restart()
            feed.flushClear()
        }
    }

    function showToast(text, isError) {
        toastText = text
        toastIsError = isError
        toastTimer.restart()
    }
    Timer { id: toastTimer; interval: 4000; onTriggered: win.toastText = "" }

    Backdrop { anchors.fill: parent }

    SignInForm { anchors.fill: parent; visible: !win.signedIn; appName: qsTr("Notifications") }

    Item {
        id: menuHost
        anchors.fill: parent
        visible: win.signedIn

        ColumnLayout {
            id: page
            anchors.fill: parent
            anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
            visible: win.signedIn
            spacing: 0

            // The one line above the list: the title on the left, the clear and the filter on the right.
            // Everything inside is 680 px wide and centred, like the rows.
            GlassPanel {
                Layout.fillWidth: true
                Layout.preferredHeight: header.implicitHeight + 24
                strong: true
                radius: 0
                edgeTop: false
                border.width: 0
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.hairline }
                ColumnLayout {
                    id: header
                    objectName: "filterColumn"
                    anchors { horizontalCenter: parent.horizontalCenter; verticalCenter: parent.verticalCenter }
                    width: Math.min(parent.width - 32, 680)
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        TaosText {
                            id: title
                            Layout.fillWidth: true
                            text: qsTr("Notifications")
                            font.pixelSize: Look.isCompact(Window.width) ? Look.phoneTitle : 26
                            font.weight: Font.Bold
                            color: Look.text
                            Accessible.ignored: false
                            Accessible.role: Accessible.Heading
                            Accessible.name: text
                        }
                        Rectangle {
                            visible: feed.unreadCount > 0
                            implicitWidth: Math.max(20, countText.implicitWidth + 12)
                            height: 20; radius: 10
                            color: Look.raised
                            border.width: 1; border.color: Look.hairline
                            Accessible.role: Accessible.StaticText
                            Accessible.name: qsTr("%1 unread").arg(feed.unreadCount)
                            TaosText { id: countText; anchors.centerIn: parent; text: feed.unreadCount
                                       font.pixelSize: Look.caption; font.weight: Font.DemiBold; color: Look.text }
                        }
                        Chip {
                            objectName: "pausedChip"
                            visible: feed.running && feed.loaded && !feed.live
                            text: qsTr("paused")
                            tone: "warning"
                            accessibleName: qsTr("live updates paused")
                        }
                        Item { Layout.fillWidth: true }
                        RoundButton {
                            id: filterButton
                            objectName: "filterButton"
                            glyph: "filter"
                            size: Look.phoneRoom(Window.width) ? Look.minHit : 36
                            primary: feed.levelFilter !== "" || feed.sourceFilter !== "" || feed.unreadOnly
                            accessibleName: (feed.levelFilter !== "" || feed.sourceFilter !== "" || feed.unreadOnly)
                                         ? qsTr("Show only some, on") : qsTr("Show only some")
                            onClicked: filterMenu.open()
                        }
                        PillButton {
                            objectName: "clearAll"
                            visible: !Look.phoneRoom(Window.width)
                            text: feed.levelFilter !== "" || feed.sourceFilter !== "" || feed.unreadOnly
                             ? qsTr("Clear these") : qsTr("Clear all")
                            glyph: "trash"
                            big: true
                            enabled: feed.clearableCount > 0
                            onClicked: feed.clearAll()
                        }
                    }
                }
            }

            // ---- list ------------------------------------------------------------------
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                // A plain column of rows (at most the pinned requests plus 100): rows change height
                // as consent blocks load, and a virtualised list does not lay that out reliably.
                Flickable {
                    id: list
                    objectName: "notificationList"
                    anchors.fill: parent
                    readonly property int count: rowRepeater.count
                    visible: count > 0
                    clip: true
                    contentWidth: width
                    contentHeight: stack.height + 20
                    boundsBehavior: Flickable.StopAtBounds
                    Accessible.role: Accessible.List
                    Accessible.name: qsTr("Notifications")
                    C.ScrollBar.vertical: C.ScrollBar {
                        interactive: Look.phoneRoom(Window.width) ? false : undefined
                        active: true
                        policy: C.ScrollBar.AsNeeded
                        contentItem: Rectangle {
                            implicitWidth: 6; radius: 3; color: Look.scrollbar
                            opacity: parent.active ? 1 : 0
                            Behavior on opacity { NumberAnimation { duration: Look.base } }
                        }
                    }
                    function ensureVisible(item) {
                        const top = item.y + stack.y, bottom = top + item.height
                        if (top < contentY) contentY = Math.max(0, top - 8)
                        else if (bottom > contentY + height) contentY = Math.min(contentHeight - height, bottom - height + 8)
                    }
                    Column {
                        id: stack
                        objectName: "notificationStack"
                        y: 10
                        x: (list.width - width) / 2
                        width: Math.min(Math.max(list.width - 24, 0), 680)
                        spacing: 8
                        move: Transition { NumberAnimation { properties: "y"; duration: Look.base; easing.type: Easing.OutCubic } }
                        function regroup() {
                            let last = ""
                            for (let i = 0; i < rowRepeater.count; i++) {
                                const it = rowRepeater.itemAt(i)
                                if (!it) continue
                                it.heading = it.group !== last ? it.group : ""
                                last = it.group
                            }
                        }
                        Repeater {
                            id: rowRepeater
                            model: feed.model
                            onItemAdded: Qt.callLater(stack.regroup)
                            onItemRemoved: Qt.callLater(stack.regroup)
                            delegate: NotificationRow {
                                store: feed
                                onIndexChanged: Qt.callLater(stack.regroup)
                                onGroupChanged: Qt.callLater(stack.regroup)
                                onFocusNeighbour: (delta) => {
                                    const it = rowRepeater.itemAt(index + delta)
                                    if (!it) return
                                    list.ensureVisible(it)
                                    it.focusHeader()
                                }
                            }
                        }
                    }
                }

                TaosText {
                    visible: list.count === 0 && !feed.loaded && feed.errorText === ""
                    anchors.centerIn: parent
                    text: qsTr("Loading...")
                    color: Look.textTertiary
                }
                TaosText {
                    objectName: "emptyState"
                    anchors.centerIn: parent
                    visible: list.count === 0 && feed.loaded && feed.totalCount === 0 && feed.errorText === ""
                    text: qsTr("No new notifications")
                    font.pixelSize: Look.body
                    color: Look.textSecondary
                }
                ColumnLayout {
                    anchors.centerIn: parent
                    spacing: 12
                    visible: list.count === 0 && feed.loaded && feed.totalCount > 0
                    EmptyState { glyph: "filter"; title: qsTr("Nothing here with this filter")
                                 detail: qsTr("No notification fits these filters.")
                                 Layout.alignment: Qt.AlignHCenter }
                    TaosButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Show everything")
                                 onClicked: { feed.levelFilter = ""; feed.sourceFilter = ""; feed.unreadOnly = false } }
                }
                ColumnLayout {
                    objectName: "errorState"
                    anchors.centerIn: parent
                    spacing: 12
                    visible: list.count === 0 && feed.errorText !== ""
                    EmptyState { glyph: "alert"; tone: "error"; title: qsTr("Can't load notifications")
                                 detail: qsTr("Check that your home server is on and connected, then try again.")
                                 Layout.alignment: Qt.AlignHCenter }
                    TaosButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Try again"); glyph: "history"; onClicked: feed.refresh() }
                }
                // A failed refresh with rows on screen: keep the rows, say so.
                Rectangle {
                    visible: list.count > 0 && feed.errorText !== ""
                    anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 8 }
                    radius: 12; height: 24; width: staleText.implicitWidth + 24
                    color: Look.tint(Look.warning, 0.2); border.width: 1; border.color: Look.tint(Look.warning, 0.4)
                    TaosText { id: staleText; anchors.centerIn: parent; text: qsTr("Could not refresh. Showing the last list.")
                               font.pixelSize: Look.caption; color: Look.warning }
                }
            }

            // ---- undo of a clear, above the bottom edge -------------------------------------
            Rectangle {
                id: undoBar
                Layout.fillWidth: true
                Layout.preferredHeight: undoText.implicitHeight + 24
                visible: feed.clearPending > 0
                radius: 0
                color: Look.raised
                border.width: 0
                RowLayout {
                    anchors { top: parent.top; bottom: parent.bottom; horizontalCenter: parent.horizontalCenter }
                    width: Math.min(parent.width - 24, 680)
                    spacing: 8
                    TaosText {
                        id: undoText
                        Layout.fillWidth: true
                        text: feed.clearPending === 1 ? qsTr("1 cleared") : qsTr("%1 cleared").arg(feed.clearPending)
                        font.pixelSize: Look.body
                        color: Look.text
                    }
                    PillButton {
                        objectName: "undoClear"
                        text: qsTr("Undo")
                        glyph: "undo"
                        onClicked: feed.undoClear()
                    }
                }
            }
        }
    }

    // The filter menu, a direct child of the window, for filter options.
    FilterMenu {
        id: filterMenu
        objectName: "filterMenu"
        sources: feed.sources
        currentSource: feed.sourceFilter
        levelFilter: feed.levelFilter
        unreadOnly: feed.unreadOnly
        markAllAvailable: feed.unreadCount > 0
        onChosenSource: (ids) => feed.sourceFilter = ids
        onChosenUnread: (on) => feed.unreadOnly = on
        onMarkAllReadClicked: feed.markAllRead()
        anchor: Qt.point(filterButton.x + filterButton.width / 2, filterButton.y)
    }

    // transient message (action failures, open-app requests)
    Rectangle {
        id: toast
        visible: opacity > 0
        opacity: win.toastText !== "" ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Look.base } }
        anchors { bottom: parent.bottom; bottomMargin: 66; horizontalCenter: parent.horizontalCenter }
        width: Math.min(parent.width - 32, toastLabel.implicitWidth + 28)
        height: 34; radius: 17
        color: Look.raised
        border.width: 1
        border.color: win.toastIsError ? Look.tint(Look.danger, 0.5) : Look.glassStroke
        Accessible.role: win.toastIsError ? Accessible.AlertMessage : Accessible.StaticText
        Accessible.name: win.toastText
        TaosText {
            id: toastLabel
            anchors.centerIn: parent
            width: Math.min(implicitWidth, toast.width - 24)
            text: win.toastText
            elide: Text.ElideRight
            color: win.toastIsError ? Look.danger : Look.text
        }
    }
}