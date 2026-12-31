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
    property string toastText: ""
    property bool toastIsError: false
    readonly property bool phone: Look.phoneRoom(width)
    property bool undoShown: false
    property bool historyOpen: false
    readonly property bool clearPillOn: clearPill.item !== null && clearPill.item.enabled
    readonly property bool filtered: feed.levelFilter !== "" || feed.sourceFilter !== "" || feed.unreadOnly
    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    NotificationFeed {
        id: feed
        objectName: "feed"
        running: win.signedIn
        onActionFailed: (text) => win.showToast(text, true)
        onOpenAppRequested: (appId, props) => win.showToast(qsTr("Opening %1").arg(appId.replace("my.taos.", "").replace(/^./, (c) => c.toUpperCase())), false)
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
        // The bar is shown and hidden here, so that the focus can be read before Undo goes:
        // it moves on to the filter button, never to nowhere.
        function onClearPendingChanged() {
            const show = feed.clearPending > 0
            const had = undoButton.activeFocus
            const reason = undoButton.visualFocus ? Qt.TabFocusReason : Qt.PopupFocusReason
            win.undoShown = show
            if (!show && had) filterButton.forceActiveFocus(reason)
        }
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

    function openHistory(byKeys) {
        historyOpen = true
        historyPage.opened(byKeys)
    }
    function closeHistory(byKeys) {
        historyOpen = false
        historyButton.forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.PopupFocusReason)
    }
    // signed out: the next person must not see these
    onSignedInChanged: if (!signedIn) { historyOpen = false; historyPage.forget() }

    Backdrop { anchors.fill: parent }

    SignInForm { anchors.fill: parent; visible: !win.signedIn; appName: qsTr("Notifications") }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        visible: win.signedIn && !win.historyOpen
        spacing: 0

        // ---- the head: on the page, as wide as the list -------------------------------
        // One line. When the title at its smallest size does not fit beside the buttons
        // (a narrow window, a wide font, a long word), the buttons go to a line below.
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: head.height + 14
            // never shown: how wide the title is at the smallest size it may take
            TaosText {
                id: titleSmallest
                visible: false
                text: pageTitle.text
                font.pixelSize: pageTitle.minimumPixelSize
                font.weight: pageTitle.font.weight
                Accessible.ignored: true
            }
            GridLayout {
                id: head
                objectName: "filterColumn"
                readonly property real titleNeeds: pageTitle.Layout.leftMargin + Math.ceil(titleSmallest.implicitWidth) + 1
                                                   + (pausedChip.visible ? pausedChip.implicitWidth + titleLine.spacing : 0)
                readonly property bool twoLines: width < titleNeeds + columnSpacing + actions.implicitWidth
                x: (parent.width - width) / 2
                y: 8
                width: Math.min(parent.width - 24, 680)
                columns: twoLines ? 1 : 2
                columnSpacing: 8
                rowSpacing: 6
                RowLayout {
                    id: titleLine
                    Layout.fillWidth: true
                    spacing: 8
                    TaosText {
                        id: pageTitle
                        objectName: "pageTitle"
                        Layout.fillWidth: true
                        Layout.maximumWidth: implicitWidth
                        Layout.leftMargin: win.phone ? 8 : 4
                        text: qsTr("Notifications")
                        font.pixelSize: win.phone ? Look.phoneTitle : 26
                        font.weight: Font.Bold
                        // beside the buttons in a small window: smaller, never cut (then two lines)
                        fontSizeMode: Text.HorizontalFit
                        minimumPixelSize: Look.cardTitle
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                        Accessible.description: feed.unreadCount > 0 ? qsTr("%1 unread").arg(feed.unreadCount) : ""
                    }
                    Chip {
                        id: pausedChip
                        objectName: "pausedChip"
                        visible: feed.running && feed.loaded && !feed.live
                        text: qsTr("paused")
                        tone: "warning"
                        accessibleName: qsTr("live updates paused")
                    }
                    Item { Layout.fillWidth: true }
                }
                RowLayout {
                    id: actions
                    Layout.alignment: Qt.AlignRight
                    spacing: 8
                    // on a phone this is a line of the menu
                    Loader {
                        id: clearPill
                        active: !win.phone
                        visible: active
                        sourceComponent: PillButton {
                            objectName: "clearAll"
                            big: true
                            text: win.filtered ? qsTr("Clear these") : qsTr("Clear all")
                            enabled: feed.clearableCount > 0
                            // while the bar is shown, Undo is the next stop
                            KeyNavigation.tab: win.undoShown ? undoButton : null
                            onClicked: {
                                const byKeys = visualFocus   // read first: the pill goes off and loses it
                                feed.clearAll()
                                if (byKeys && win.undoShown) undoButton.forceActiveFocus(Qt.TabFocusReason)
                            }
                        }
                    }
                    RoundButton {
                        id: historyButton
                        objectName: "earlierButton"
                        glyph: "clock"
                        accessibleName: qsTr("History")
                        onClicked: win.openHistory(visualFocus)
                    }
                    RoundButton {
                        id: filterButton
                        objectName: "filterButton"
                        glyph: "filter"
                        primary: win.filtered
                        accessibleName: win.filtered ? qsTr("Show only some, on") : qsTr("Show only some")
                        onClicked: { filterMenu.byKeyboard = visualFocus; filterMenu.open() }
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
                contentHeight: stack.height + 20 + (undoBar.visible ? undoBar.height + 16 : 0)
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
            RowLayout {
                anchors.centerIn: parent
                spacing: 12
                visible: list.count === 0 && feed.loaded && feed.totalCount > 0
                TaosText { text: qsTr("Nothing here with this filter"); color: Look.textSecondary }
                PillButton {
                    objectName: "showEverything"
                    big: true
                    text: qsTr("Show everything")
                    onClicked: { feed.levelFilter = ""; feed.sourceFilter = ""; feed.unreadOnly = false }
                }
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
    }

    EarlierPage {
        id: historyPage
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        visible: win.signedIn && win.historyOpen
        store: feed
        phone: win.phone
        onBack: (byKeys) => win.closeHistory(byKeys)
    }

    FilterMenu {
        id: filterMenu
        store: feed
        button: filterButton
        undo: undoButton
        sheet: win.phone
    }

    // what was just cleared can be taken back until it is sent
    Rectangle {
        id: undoBar
        objectName: "undoBar"
        // it belongs to the list: not over the history
        visible: win.signedIn && win.undoShown && !win.historyOpen
        anchors { bottom: parent.bottom; bottomMargin: 16; horizontalCenter: parent.horizontalCenter }
        width: undoRow.implicitWidth + 24
        height: undoRow.implicitHeight + 12
        radius: height / 2
        color: Look.raised
        border.width: 1
        border.color: Look.glassStroke
        RowLayout {
            id: undoRow
            anchors.centerIn: parent
            spacing: 16
            TaosText {
                objectName: "undoText"
                Layout.leftMargin: 8
                text: feed.clearPending === 1 ? qsTr("1 cleared") : qsTr("%1 cleared").arg(feed.clearPending)
                Accessible.ignored: false
                Accessible.role: Accessible.AlertMessage
                Accessible.name: text
            }
            PillButton {
                id: undoButton
                objectName: "undoClear"
                // after Clear all, then on along the head; the pill leads here, so the
                // ordinary Tab round does not stop here a second time
                focusPolicy: win.clearPillOn ? Qt.ClickFocus : Qt.StrongFocus
                KeyNavigation.tab: win.clearPillOn ? historyButton : null
                big: true
                text: qsTr("Undo")
                onClicked: feed.undoClear()
            }
        }
    }

    // transient message (action failures, open-app requests)
    Rectangle {
        id: toast
        visible: opacity > 0
        opacity: win.toastText !== "" ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Look.base } }
        anchors { bottom: parent.bottom; bottomMargin: undoBar.visible ? undoBar.height + 24 : 16; horizontalCenter: parent.horizontalCenter }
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
