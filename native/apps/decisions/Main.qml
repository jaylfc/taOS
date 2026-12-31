// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Decisions: the human-in-the-loop inbox. Agents ask, the user answers once.
// Pending external-agent access requests and scope requests sit above the
// questions and use the same consent component as the Notifications app. All
// state is the controller's; this window holds only unsent text.
TaosWindow {
    id: win
    width: 1240
    height: 800
    minimumWidth: 420
    minimumHeight: 460
    title: qsTr("Decisions")
    objectName: "decisionsWindow"

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    property int tab: 0                         // 0 waiting, 1 archive, 2 withdrawn
    property bool pendingLoaded: false
    property bool accessLoaded: false
    property bool scopeLoaded: false
    readonly property int pendingCount: pendingQ.model.count
    readonly property int accessCount: accessQ.model.count
    readonly property int scopeCount: scopeQ.model.count
    readonly property int waitingCount: pendingCount + accessCount + scopeCount
    readonly property bool stale: signedIn && pendingLoaded && !pendingQ.live
    readonly property bool narrow: Look.isCompact(width)
    // Window.width is not valid on the window itself. `width` is that same number.
    readonly property int sideMargin: Look.phoneRoom(width) ? 20 : 36
    property string selectedKey: ""
    // The window opened wide, and the lists were not in yet. The first row is still owed
    // even if a phone size arrives before they do.
    property bool oweWidePick: false
    // Where the open row sat, kept after a refresh drops it so the next row can take its place.
    property int heldIndex: -1
    property string heldKey: ""
    onSelectedKeyChanged: { detailFlick.contentY = 0; rememberPlace() }
    property bool userSelected: false
    readonly property bool showEarlier: tab !== 0
    property int rev: 0
    readonly property int serverMaxLimit: 500
    property int answeredLimit: 200
    property bool answeredHasMore: false
    property bool answeredLoadPending: false
    readonly property bool answeredAtCap: answeredHasMore && answeredLimit >= serverMaxLimit
    readonly property bool answeredCanLoadMore: answeredHasMore && answeredLimit < serverMaxLimit
    property int withdrawnLimit: 200
    property bool withdrawnHasMore: false
    property bool withdrawnLoadPending: false
    readonly property bool withdrawnAtCap: withdrawnHasMore && withdrawnLimit >= serverMaxLimit
    readonly property bool withdrawnCanLoadMore: withdrawnHasMore && withdrawnLimit < serverMaxLimit
    onAnsweredLimitChanged: if (signedIn) { answeredLoadPending = true; Qt.callLater(() => answeredQ.refresh()) }
    onWithdrawnLimitChanged: if (signedIn && (tab === 2 || side.hasSearch)) { withdrawnLoadPending = true; Qt.callLater(() => withdrawnQ.refresh()) }
    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    readonly property var decisionRoles: ["id", "from_agent", "project_id", "question", "type", "options", "context", "priority",
        "status", "answer", "created_at", "answered_at", "notes", "metadata", "parent_decision_id", "withdraw_reason",
        "withdrawn_at", "withdrawn_by"]
    // Decisions raised by an agent arrive with a notification; answers, notes and withdrawals have their own kinds.
    readonly property var decisionKinds: ["decision.answered", "decision.note", "decision.withdrawn", "notification.added"]

    // Launch arguments, also those of a second launch while this one runs: --tab=pending|archive|withdrawn,
    // --item=<decision id> and --kind=<metadata kind> (what a clicked notification is about).
    property string wantItem: ""
    property string wantKind: ""
    function readArgs(args) {
        for (let i = 0; i < args.length; i++) {
            const at = ["pending", "archive", "withdrawn"].indexOf(args[i].substring(6))
            if (args[i].indexOf("--tab=") === 0 && at >= 0) tab = at
            else if (args[i].indexOf("--item=") === 0) { wantItem = args[i].substring(7); wantKind = ""; tab = 0 }
            else if (args[i].indexOf("--kind=") === 0) { wantKind = args[i].substring(7); wantItem = ""; tab = 0 }
        }
    }
    Component.onCompleted: { oweWidePick = !Look.isCompact(width); readArgs(Qt.application.arguments); ensureSelection() }
    Connections {
        target: Taos
        function onActivated(args) {
            win.readArgs(args)
            win.reveal()
            if (win.signedIn) pendingQ.refresh()    // the item may be newer than the list
        }
    }
    // The item may arrive with a later load than the first: it is looked for until found, for 10 s, so that one
    // answered meanwhile never makes the window jump long after the click.
    Timer { id: giveUp; interval: 10000; onTriggered: win.wantItem = win.wantKind = "" }
    onWantItemChanged: if (wantItem !== "") giveUp.restart()
    onWantKindChanged: if (wantKind !== "") giveUp.restart()

    function agentNameFrom(fromAgent) {
        const s = String(fromAgent || "")
        return s.charAt(0) === "@" ? s.slice(1) : s
    }

    function decisionKey(id) { return "decision:" + id }
    function accessKey(id) { return "access:" + id }
    function scopeKey(id) { return "scope:" + id }

    function shortTime(ts) {
        const t = Format.relativeTime(ts, Format.tick)
        return String(t).replace(" minutes ago", " min").replace(" minute ago", " min").replace(" hours ago", " h").replace(" hour ago", " h").replace(" days ago", " d").replace(" day ago", " d")
    }

    function waitingRows() {
        const stamp = win.rev
        const out = []
        if (stamp < 0) return out
        for (let i = 0; i < accessQ.model.count; i++) {
            const m = accessQ.model.get(i)
            out.push({ key: accessKey(m.id), kind: "access", id: m.id,
                       name: m.identity_claim || "", status: qsTr("Wants access"),
                       time: "", glyph: "bot", person: false, personKey: m.identity_claim || "", attention: true })
        }
        for (let j = 0; j < scopeQ.model.count; j++) {
            const m = scopeQ.model.get(j)
            const who = m.agent_display_name || m.canonical_id || ""
            out.push({ key: scopeKey(m.id), kind: "scope", id: m.id,
                       name: who, status: qsTr("Wants more rights"),
                       time: shortTime(m.created_ts), glyph: "bot", person: false, personKey: m.canonical_id || "", attention: true })
        }
        for (let k = 0; k < pendingQ.model.count; k++) {
            const m = pendingQ.model.get(k)
            out.push({ key: decisionKey(m.id), kind: "decision", id: m.id,
                       name: agentNameFrom(m.from_agent), status: m.question || "",
                       time: shortTime(m.created_at), glyph: "bot", person: false, personKey: m.from_agent || "", attention: false })
        }
        return out
    }

    function answeredRows() {
        const stamp = win.rev
        const items = []
        if (stamp < 0) return []
        for (let i = 0; i < answeredQ.model.count; i++) {
            const m = answeredQ.model.get(i)
            items.push(m)
        }
        items.sort(function (a, b) {
            const ta = a.answered_at || (a.answer && a.answer.answered_at) || a.created_at || 0
            const tb = b.answered_at || (b.answer && b.answer.answered_at) || b.created_at || 0
            return tb - ta
        })
        const out = []
        for (let j = 0; j < items.length; j++) {
            const m = items[j]
            out.push({ key: "answered:" + m.id, kind: "answered", id: m.id,
                       name: agentNameFrom(m.from_agent), status: m.question || "",
                       time: shortTime(m.answered_at || (m.answer && m.answer.answered_at) || m.created_at),
                       glyph: "bot", person: false, personKey: m.from_agent || "" })
        }
        return out
    }

    function withdrawnRows() {
        const stamp = win.rev
        const items = []
        if (stamp < 0) return []
        for (let i = 0; i < withdrawnQ.model.count; i++) {
            const m = withdrawnQ.model.get(i)
            items.push(m)
        }
        items.sort(function (a, b) {
            const ta = a.withdrawn_at || a.created_at || 0
            const tb = b.withdrawn_at || b.created_at || 0
            return tb - ta
        })
        const out = []
        for (let j = 0; j < items.length; j++) {
            const m = items[j]
            out.push({ key: "withdrawn:" + m.id, kind: "withdrawn", id: m.id,
                       name: agentNameFrom(m.from_agent), status: m.question || "",
                       time: shortTime(m.withdrawn_at || m.created_at),
                       glyph: "bot", person: false, personKey: m.from_agent || "" })
        }
        return out
    }

    readonly property var waiting: waitingRows()
    readonly property var answered: answeredRows()
    readonly property var withdrawn: withdrawnRows()

    function waitingIndex(key) {
        for (let i = 0; i < waiting.length; i++)
            if (waiting[i].key === key) return i
        return -1
    }

    function rememberPlace() {
        const i = waitingIndex(selectedKey)
        if (i >= 0) { heldIndex = i; heldKey = selectedKey }
    }

    function isWaitingKey(key) {
        return waitingIndex(key) >= 0
    }

    function firstWaitingKey() {
        return waiting.length > 0 ? waiting[0].key : ""
    }

    function pickKey(key) {
        selectedKey = key
        userSelected = true
    }

    function backToList() {
        if (narrow) { selectedKey = ""; tab = 0 }
    }

    function reveal() {
        if (wantItem === "" && wantKind === "") return
        let found = null
        for (let i = 0; i < decisionRepeater.count; i++) {
            const slot = decisionRepeater.itemAt(i)
            if (!slot || !slot.modelData) continue
            const meta = slot.modelData.metadata
            const match = slot.modelData.id === wantItem || (wantKind !== "" && !!meta && meta.kind === wantKind)
            if (match && (!found || slot.modelData.created_at > found.modelData.created_at)) found = slot
        }
        if (!found || !found.item) return
        wantItem = wantKind = ""
        for (let i = 0; i < decisionRepeater.count; i++) {
            const slot = decisionRepeater.itemAt(i)
            if (slot && slot.item) slot.item.revealed = false
        }
        found.item.revealed = true
        selectedKey = found.key
        userSelected = true
        tab = 0
        found.item.forceActiveFocus(Qt.OtherFocusReason)
    }

    function focusSelected() {
        if (showEarlier) return
        for (let i = 0; i < decisionRepeater.count; i++) {
            const it = decisionRepeater.itemAt(i)
            if (it && it.visible && it.item) { it.item.forceActiveFocus(Qt.OtherFocusReason); return }
        }
        for (let j = 0; j < accessRepeater.count; j++) {
            const it = accessRepeater.itemAt(j)
            if (it && it.visible && it.item) { it.item.focusFirst(); return }
        }
        for (let k = 0; k < scopeRepeater.count; k++) {
            const it = scopeRepeater.itemAt(k)
            if (it && it.visible && it.item) { it.item.focusFirst(); return }
        }
    }

    function ensureSelection() {
        if (wantItem !== "" || wantKind !== "") return
        if (focusAfterIndex >= 0) return
        const loaded = (win.pendingLoaded || pendingQ.errorText !== "")
            && (win.accessLoaded || accessQ.errorText !== "")
            && (win.scopeLoaded || scopeQ.errorText !== "")
        if (!loaded) return
        if (selectedKey.indexOf("answered:") === 0 || selectedKey.indexOf("withdrawn:") === 0) return
        const rows = waiting
        if (rows.length === 0) {
            if (tab === 0 && selectedKey !== "") selectedKey = ""
            oweWidePick = false
            return
        }
        if (selectedKey !== "" && isWaitingKey(selectedKey)) {
            rememberPlace()
            oweWidePick = false
            return
        }
        // Nothing chosen, or it is really gone. A wide window takes the first row.
        // A window that opened wide still does, if the lists landed after it was narrowed.
        if (narrow && !oweWidePick) {
            if (!userSelected) selectedKey = ""
            return
        }
        selectedKey = rows[0].key
        oweWidePick = false
    }

    onWaitingChanged: ensureSelection()
    onNarrowChanged: ensureSelection()

    function openRow(key) {
        if (key === "") return
        if (key.indexOf("answered:") === 0 || key.indexOf("withdrawn:") === 0) {
            selectedKey = key
            userSelected = true
            tab = 0
            return
        }
        selectedKey = key
        userSelected = true
        tab = 0
        Qt.callLater(() => focusSelected())
    }

    function moveSelection(delta) {
        const next = side.keyAfter(selectedKey, delta)
        if (next !== "") {
            side.scrollToKey(next)
            openRow(next)
        }
    }

    function refreshAll() {
        pendingQ.refresh(); accessQ.refresh(); scopeQ.refresh(); answeredQ.refresh(); withdrawnQ.refresh()
    }
    onActiveChanged: if (active && signedIn) refreshAll()      // silent refresh on window focus
    onTabChanged: {
        if (tab === 2) withdrawnQ.refresh()
        if (tab === 1) answeredQ.refresh()
    }

    LiveQuery {
        id: pendingQ
        objectName: "pendingQuery"
        op: "decisions.list"
        args: ({ status: "pending" })
        eventKinds: win.decisionKinds
        roles: win.decisionRoles
        running: win.signedIn
        onLoaded: { win.pendingLoaded = true; win.rev++; Qt.callLater(win.reveal); Qt.callLater(win.ensureSelection) }
        onErrorChanged: if (errorText !== "") Qt.callLater(win.ensureSelection)
    }
    LiveQuery {
        id: answeredQ
        objectName: "answeredQuery"
        op: "decisions.list"
        args: ({ status: "answered", limit: win.answeredLimit })
        eventKinds: win.decisionKinds
        roles: win.decisionRoles
        running: win.signedIn
        onLoaded: {
            win.answeredLoadPending = false
            win.answeredHasMore = answeredQ.model.count >= win.answeredLimit
            win.rev++
            if (answeredFlick.wantMoreWhileLoading) {
                answeredFlick.wantMoreWhileLoading = false
                Qt.callLater(answeredFlick.maybeLoadMore)
            }
        }
        onErrorChanged: if (errorText !== "") win.answeredLoadPending = false
    }
    LiveQuery {
        id: withdrawnQ
        objectName: "withdrawnQuery"
        op: "decisions.list"
        args: ({ status: "withdrawn", limit: win.withdrawnLimit })
        eventKinds: win.decisionKinds
        roles: win.decisionRoles
        running: win.signedIn && (win.tab === 2 || side.hasSearch)
        onLoaded: {
            win.withdrawnLoadPending = false
            win.withdrawnHasMore = withdrawnQ.model.count >= win.withdrawnLimit
            win.rev++
            if (withdrawnFlick.wantMoreWhileLoading) {
                withdrawnFlick.wantMoreWhileLoading = false
                Qt.callLater(withdrawnFlick.maybeLoadMore)
            }
        }
        onErrorChanged: if (errorText !== "") win.withdrawnLoadPending = false
    }
    // GET /api/agents/auth-requests?status=pending -> {requests: [...]}   (admin; a 403 leaves the list empty)
    LiveQuery {
        id: accessQ
        objectName: "accessQuery"
        op: "http"
        args: ({ method: "GET", path: "/api/agents/auth-requests", query: { status: "pending" } })
        resultKey: "requests"
        eventKinds: ["notification.added", "decision.answered"]
        roles: ["id", "identity_claim", "framework", "requested_scopes", "reason", "project_id", "human_duration"]
        running: win.signedIn
        onLoaded: { win.accessLoaded = true; win.rev++; Qt.callLater(win.ensureSelection) }
        onErrorChanged: if (errorText !== "") Qt.callLater(win.ensureSelection)
    }
    // GET /api/agents/scope-requests?status=pending -> {requests: [...]}
    LiveQuery {
        id: scopeQ
        objectName: "scopeQuery"
        op: "http"
        args: ({ method: "GET", path: "/api/agents/scope-requests", query: { status: "pending" } })
        resultKey: "requests"
        eventKinds: ["notification.added", "decision.answered"]
        roles: ["id", "canonical_id", "agent_display_name", "requested_scopes", "project_id", "reason", "created_ts"]
        running: win.signedIn
        onLoaded: { win.scopeLoaded = true; win.rev++; Qt.callLater(win.ensureSelection) }
        onErrorChanged: if (errorText !== "") Qt.callLater(win.ensureSelection)
    }

    // After an answer the focus moves to the next pending card (the one now at the same place).
    property int focusAfterIndex: -1
    property bool focusAfterBack: false
    Connections {
        target: pendingQ
        function onLoaded() { win.focusNext() }
    }
    Connections {
        target: accessQ
        function onLoaded() { win.focusNext(); Qt.callLater(win.ensureSelection) }
    }
    Connections {
        target: scopeQ
        function onLoaded() { win.focusNext(); Qt.callLater(win.ensureSelection) }
    }

    function focusNext() {
        if (win.focusAfterIndex < 0) return
        const rows = win.waitingRows()
        // A refresh of a list that still holds the answered row is not the one that dropped it.
        if (win.selectedKey !== "") {
            for (let n = 0; n < rows.length; n++)
                if (rows[n].key === win.selectedKey) return
        }
        if (rows.length === 0) {
            win.focusAfterIndex = -1
            win.focusAfterBack = false
            win.selectedKey = ""
            return
        }
        const i = Math.min(win.focusAfterIndex, rows.length - 1)
        win.focusAfterIndex = -1
        const nextKey = rows[i].key
        const goList = win.narrow && !(Look.phoneRoom(win.width) && rows.length > 0)
        if (goList) {
            win.focusAfterBack = false
            win.selectedKey = ""
            return
        }
        win.focusAfterBack = false
        win.selectedKey = nextKey
        Qt.callLater(() => win.focusSelected())
    }

    // The index of the row that was just answered, even when a refresh has already dropped it.
    // The open row was removed. The success callback never runs: the card is already gone.
    // Take the row now at the same place.
    function noteRowLeft() {
        if (selectedKey === "" || selectedKey !== heldKey || heldIndex < 0) return
        if (focusAfterIndex < 0) placeFocusAfter()
        focusNext()
    }

    function placeFocusAfter() {
        let at = waitingIndex(selectedKey)
        if (at < 0 && selectedKey === heldKey) at = heldIndex
        focusAfterIndex = at >= 0 ? at : 0
        focusAfterBack = narrow
    }

    function afterResolved(kind) {
        placeFocusAfter()
        if (kind === "access") { accessQ.refresh(); pendingQ.refresh() }
        else if (kind === "scope") { scopeQ.refresh(); pendingQ.refresh() }
    }

    Backdrop { anchors.fill: parent }
    SignInForm { anchors.fill: parent; visible: !win.signedIn; appName: qsTr("Decisions") }

    RowLayout {
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        visible: win.signedIn
        spacing: 0

        DecisionSide {
            id: side
            objectName: "decisionSide"
            Layout.fillHeight: true
            Layout.preferredWidth: win.narrow ? parent.width : Look.sideWidth
            visible: !win.narrow || (win.selectedKey === "" && !win.showEarlier)
            waitingRows: win.waiting
            answeredRows: win.answered
            withdrawnRows: win.withdrawn
            answeredHasMore: win.answeredHasMore
            selectedKey: win.selectedKey
            onRowChosen: (key) => win.openRow(key)
            onRowMoved: (key) => win.selectedKey = key
            onEarlierRequested: win.tab = 1
        }

        Rectangle {
            visible: !win.narrow
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            color: Look.hairline
        }

        Item {
            id: rightPane
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !win.narrow || win.selectedKey !== "" || win.showEarlier

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                // narrow back/counter header for selected question
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 12
                    Layout.rightMargin: 12
                    Layout.topMargin: 10
                    visible: win.narrow && !win.showEarlier && win.selectedKey !== "" && win.selectedKey.indexOf("answered:") !== 0 && win.selectedKey.indexOf("withdrawn:") !== 0
                    spacing: 8
                    RoundButton {
                        objectName: "backButton"
                        glyph: "chevron-left"
                        accessibleName: qsTr("Back to Decisions")
                        onClicked: win.backToList()
                    }
                    TaosText {
                        objectName: "counter"
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        text: {
                            const idx = win.waitingIndex(win.selectedKey)
                            return idx >= 0 ? qsTr("%1 of %2").arg(idx + 1).arg(win.waitingCount) : ""
                        }
                        font.pixelSize: Look.body
                        font.weight: Font.DemiBold
                        color: Look.textSecondary
                    }
                    Item { implicitWidth: 36; implicitHeight: 36 }
                }

                // earlier decisions header
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 24
                    Layout.rightMargin: 24
                    Layout.topMargin: 18
                    Layout.bottomMargin: 8
                    visible: win.showEarlier
                    spacing: 12
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        RoundButton {
                            visible: win.narrow
                            glyph: "chevron-left"
                            accessibleName: qsTr("Back to Decisions")
                            onClicked: { win.tab = 0; if (win.narrow) win.selectedKey = "" }
                        }
                        TaosText {
                            text: qsTr("Earlier decisions")
                            font.pixelSize: Look.heading
                            font.weight: Font.DemiBold
                            color: Look.text
                        }
                        Item { Layout.fillWidth: true }
                    }
                    Segmented {
                        id: earlierSeg
                        objectName: "earlierSegmented"
                        Layout.fillWidth: true
                        Layout.maximumWidth: 420
                        accessibleName: qsTr("Earlier decisions")
                        model: [
                            { id: "answered", text: qsTr("Answered") },
                            { id: "withdrawn", text: qsTr("Withdrawn") }
                        ]
                        currentId: win.tab === 2 ? "withdrawn" : "answered"
                        onActivated: (id) => { win.tab = id === "withdrawn" ? 2 : 1 }
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    // Loading / empty / error states for waiting view
                    TaosText {
                        visible: !win.showEarlier && win.selectedKey === "" && !win.pendingLoaded && pendingQ.errorText === "" && win.waitingCount === 0
                        anchors.centerIn: parent
                        text: qsTr("Loading...")
                        color: Look.textTertiary
                    }
                    EmptyState {
                        objectName: "emptyPending"
                        anchors.centerIn: parent
                        visible: !win.showEarlier && !win.narrow && win.waitingCount === 0 && win.pendingLoaded && pendingQ.errorText === "" && win.selectedKey.indexOf("answered:") !== 0 && win.selectedKey.indexOf("withdrawn:") !== 0
                        glyph: "inbox"
                        title: qsTr("No decisions waiting on you.")
                        detail: qsTr("When an agent needs an answer or access, it appears here.")
                    }
                    ColumnLayout {
                        objectName: "errorState"
                        anchors.centerIn: parent
                        spacing: 12
                        visible: !win.showEarlier && pendingQ.errorText !== "" && win.waitingCount === 0 && win.selectedKey.indexOf("answered:") !== 0
                        EmptyState {
                            glyph: "alert"
                            tone: "error"
                            title: qsTr("Can't load decisions")
                            detail: pendingQ.errorText
                            Layout.alignment: Qt.AlignHCenter
                        }
                        TaosButton {
                            Layout.alignment: Qt.AlignHCenter
                            text: qsTr("Try again")
                            glyph: "history"
                            onClicked: win.refreshAll()
                        }
                    }
                    Rectangle {
                        visible: !win.showEarlier && pendingQ.errorText !== "" && win.waitingCount > 0
                        anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 6 }
                        radius: 12; height: 24; width: staleNote.implicitWidth + 24
                        color: Look.tint(Look.warning, 0.2); border.width: 1; border.color: Look.tint(Look.warning, 0.4)
                        z: 2
                        TaosText { id: staleNote; anchors.centerIn: parent; text: qsTr("Could not refresh. Showing the last list.")
                                   font.pixelSize: Look.caption; color: Look.warning }
                    }

                    // Selected question / request detail
                    Flickable {
                        id: detailFlick
                        objectName: "detailFlick"
                        anchors.fill: parent
                        visible: !win.showEarlier && (win.selectedKey !== "" || (win.narrow && win.waitingCount === 0 && win.pendingLoaded && pendingQ.errorText === ""))
                        contentWidth: width
                        contentHeight: detailCol.implicitHeight + 48
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        C.ScrollBar.vertical: C.ScrollBar {
                            interactive: Look.phoneRoom(Window.width) ? false : undefined
                            policy: C.ScrollBar.AsNeeded
                            contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar; opacity: parent.active ? 1 : 0 }
                        }

                        Column {
                            id: detailCol
                            width: detailFlick.width
                            topPadding: 24
                            bottomPadding: 24

                            // Centered column: max 660
                            Item {
                                width: detailCol.width
                                implicitHeight: questionColumn.implicitHeight

                                ColumnLayout {
                                    id: questionColumn
                                    objectName: "pendingColumn"
                                    x: Math.max(sideMargin, (parent.width - width) / 2)
                                    width: Math.min(parent.width - 2 * sideMargin, 660)
                                    spacing: 10

                                    // Narrow empty state inside list/detail area
                                    EmptyState {
                                        objectName: "emptyPendingNarrow"
                                        Layout.fillWidth: true
                                        visible: win.narrow && win.waitingCount === 0 && win.pendingLoaded && pendingQ.errorText === "" && win.selectedKey.indexOf("answered:") !== 0
                                        glyph: "inbox"
                                        title: qsTr("No decisions waiting on you.")
                                        detail: qsTr("When an agent needs an answer or access, it appears here.")
                                    }

                                    Repeater {
                                        id: accessRepeater
                                        model: accessQ.model
                                        delegate: Item {
                                            id: accessSlot
                                            required property var modelData
                                            required property int index
                                            readonly property string key: win.accessKey(modelData.id)
                                            readonly property string requestId: modelData.id
                                            readonly property string kind: "access"
                                            readonly property var item: accessCard
                                            property string stableKey: ""
                                            Component.onCompleted: stableKey = key
                                            Component.onDestruction: if (stableKey !== "" && win.selectedKey === stableKey) win.noteRowLeft()
                                            Layout.fillWidth: true
                                            visible: win.selectedKey === key && !win.showEarlier
                                            implicitHeight: visible ? accessCard.implicitHeight : 0

                                            RequestCards {
                                                id: accessCard
                                                width: parent.width
                                                kind: "access"
                                                model: accessSlot.modelData
                                                onResolved: win.afterResolved("access")
                                                onRefetchRequested: accessQ.refresh()
                                            }
                                        }
                                    }

                                    Repeater {
                                        id: scopeRepeater
                                        model: scopeQ.model
                                        delegate: Item {
                                            id: scopeSlot
                                            required property var modelData
                                            required property int index
                                            readonly property string key: win.scopeKey(modelData.id)
                                            readonly property string requestId: modelData.id
                                            readonly property string kind: "scope"
                                            readonly property var item: scopeCard
                                            property string stableKey: ""
                                            Component.onCompleted: stableKey = key
                                            Component.onDestruction: if (stableKey !== "" && win.selectedKey === stableKey) win.noteRowLeft()
                                            Layout.fillWidth: true
                                            visible: win.selectedKey === key && !win.showEarlier
                                            implicitHeight: visible ? scopeCard.implicitHeight : 0

                                            RequestCards {
                                                id: scopeCard
                                                width: parent.width
                                                kind: "scope"
                                                model: scopeSlot.modelData
                                                onResolved: win.afterResolved("scope")
                                                onRefetchRequested: scopeQ.refresh()
                                            }
                                        }
                                    }

                                    Repeater {
                                        id: decisionRepeater
                                        objectName: "decisionRepeater"
                                        model: pendingQ.model
                                        delegate: Item {
                                            id: decisionSlot
                                            required property var modelData
                                            required property int index
                                            readonly property string key: win.decisionKey(modelData.id)
                                            readonly property var item: decisionCard
                                            property string stableKey: ""
                                            Component.onCompleted: stableKey = key
                                            Component.onDestruction: if (stableKey !== "" && win.selectedKey === stableKey) win.noteRowLeft()
                                            Layout.fillWidth: true
                                            visible: win.selectedKey === key && !win.showEarlier
                                            implicitHeight: visible ? decisionCard.implicitHeight : 0

                                            DecisionCard {
                                                id: decisionCard
                                                width: parent.width
                                                model: decisionSlot.modelData
                                                closable: win.narrow
                                                onAnswered: (id) => {
                                                    win.placeFocusAfter()
                                                    pendingQ.refresh()
                                                }
                                                onChanged: pendingQ.refresh()
                                                onClosed: win.backToList()
                                            }
                                        }
                                    }

                                    // Selected answered or withdrawn item
                                    Repeater {
                                        id: answeredDetailRepeater
                                        model: answeredQ.model
                                        delegate: Loader {
                                            id: answeredSlot
                                            required property var modelData
                                            readonly property string key: "answered:" + modelData.id
                                            Layout.fillWidth: true
                                            // Built only while it is the open question, so a hidden copy is not
                                            // the card the earlier list's history button is found on.
                                            active: win.selectedKey === key && !win.showEarlier
                                            visible: active
                                            sourceComponent: ArchiveCard {
                                                width: answeredSlot.width
                                                model: answeredSlot.modelData
                                            }
                                        }
                                    }
                                    Repeater {
                                        id: withdrawnDetailRepeater
                                        model: withdrawnQ.model
                                        delegate: Loader {
                                            id: withdrawnSlot
                                            required property var modelData
                                            readonly property string key: "withdrawn:" + modelData.id
                                            Layout.fillWidth: true
                                            active: win.selectedKey === key && !win.showEarlier
                                            visible: active
                                            sourceComponent: ArchiveCard {
                                                width: withdrawnSlot.width
                                                model: withdrawnSlot.modelData
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // Earlier decisions view (answered / withdrawn)
                    Item {
                        anchors.fill: parent
                        visible: win.showEarlier

                        Flickable {
                            id: answeredFlick
                            objectName: "answeredList"
                            anchors.fill: parent
                            clip: true
                            readonly property int count: answeredRepeater.count
                            visible: win.tab === 1 && count > 0
                            contentWidth: width
                            contentHeight: answeredCol.implicitHeight + 28
                            boundsBehavior: Flickable.StopAtBounds
                            property bool wantMoreWhileLoading: false
                            function maybeLoadMore() {
                                if (!win.answeredCanLoadMore || contentHeight <= 0 || contentY + height < contentHeight - 120) return
                                if (win.answeredLoadPending) return
                                if (answeredQ.loading) { wantMoreWhileLoading = true; return }
                                wantMoreWhileLoading = false
                                win.answeredLimit = Math.min(win.serverMaxLimit, win.answeredLimit + 200)
                            }
                            onContentYChanged: maybeLoadMore()
                            onAtYEndChanged: if (atYEnd) maybeLoadMore()
                            C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar; opacity: parent.active ? 1 : 0 } }
                            ColumnLayout {
                                id: answeredCol
                                x: (answeredFlick.width - width) / 2; y: 14
                                width: Math.min(answeredFlick.width - 2 * sideMargin, 660)
                                spacing: 10
                                Repeater { id: answeredRepeater; model: answeredQ.model; delegate: ArchiveCard { Layout.fillWidth: true } }
                                TaosButton {
                                    objectName: "loadMoreAnswered"
                                    visible: win.answeredCanLoadMore
                                    Layout.alignment: Qt.AlignHCenter
                                    text: answeredQ.loading ? qsTr("Loading more...") : qsTr("Load more")
                                    enabled: !answeredQ.loading
                                    onClicked: win.answeredLimit = Math.min(win.serverMaxLimit, win.answeredLimit + 200)
                                }
                                TaosText {
                                    objectName: "answeredCapNote"
                                    visible: win.answeredAtCap
                                    Layout.alignment: Qt.AlignHCenter
                                    topPadding: 6
                                    bottomPadding: 6
                                    text: qsTr("Older decisions are not shown yet.")
                                    font.pixelSize: Look.small
                                    color: Look.textSecondary
                                }
                            }
                        }
                        EmptyState { objectName: "emptyArchive"; anchors.centerIn: parent
                                     visible: win.tab === 1 && answeredRepeater.count === 0 && !answeredQ.loading
                                     glyph: "check"; title: qsTr("No answered decisions yet.") }

                        Flickable {
                            id: withdrawnFlick
                            objectName: "withdrawnList"
                            anchors.fill: parent
                            clip: true
                            readonly property int count: withdrawnRepeater.count
                            visible: win.tab === 2 && count > 0
                            contentWidth: width
                            contentHeight: withdrawnCol.implicitHeight + 28
                            boundsBehavior: Flickable.StopAtBounds
                            property bool wantMoreWhileLoading: false
                            function maybeLoadMore() {
                                if (!win.withdrawnCanLoadMore || contentHeight <= 0 || contentY + height < contentHeight - 120) return
                                if (win.withdrawnLoadPending) return
                                if (withdrawnQ.loading) { wantMoreWhileLoading = true; return }
                                wantMoreWhileLoading = false
                                win.withdrawnLimit = Math.min(win.serverMaxLimit, win.withdrawnLimit + 200)
                            }
                            onContentYChanged: maybeLoadMore()
                            onAtYEndChanged: if (atYEnd) maybeLoadMore()
                            C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar; opacity: parent.active ? 1 : 0 } }
                            ColumnLayout {
                                id: withdrawnCol
                                x: (withdrawnFlick.width - width) / 2; y: 14
                                width: Math.min(withdrawnFlick.width - 2 * sideMargin, 660)
                                spacing: 10
                                Repeater { id: withdrawnRepeater; model: withdrawnQ.model; delegate: ArchiveCard { Layout.fillWidth: true } }
                                TaosButton {
                                    objectName: "loadMoreWithdrawn"
                                    visible: win.withdrawnCanLoadMore
                                    Layout.alignment: Qt.AlignHCenter
                                    text: withdrawnQ.loading ? qsTr("Loading more...") : qsTr("Load more")
                                    enabled: !withdrawnQ.loading
                                    onClicked: win.withdrawnLimit = Math.min(win.serverMaxLimit, win.withdrawnLimit + 200)
                                }
                                TaosText {
                                    objectName: "withdrawnCapNote"
                                    visible: win.withdrawnAtCap
                                    Layout.alignment: Qt.AlignHCenter
                                    topPadding: 6
                                    bottomPadding: 6
                                    text: qsTr("Older decisions are not shown yet.")
                                    font.pixelSize: Look.small
                                    color: Look.textSecondary
                                }
                            }
                        }
                        EmptyState { objectName: "emptyWithdrawn"; anchors.centerIn: parent
                                     visible: win.tab === 2 && withdrawnRepeater.count === 0 && !withdrawnQ.loading
                                     glyph: "x"; title: qsTr("No withdrawn decisions.") }
                    }
                }
            }
        }
    }

    // A text field or a button has the key. Escape then stays with it (a popup closes, a field keeps
    // the question). With nothing of that kind focused, Escape on a phone returns to the list.
    readonly property bool controlFocused: {
        let i = win.activeFocusItem
        while (i) {
            if (i.cursorPosition !== undefined && i.text !== undefined) return true
            if (i.pressed !== undefined && i.checked !== undefined) return true
            i = i.parent
        }
        return false
    }

    // Keyboard navigation
    Shortcut {
        sequences: ["Escape"]
        enabled: win.signedIn && !win.controlFocused
        onActivated: {
            if (win.narrow && (win.selectedKey !== "" || win.tab !== 0)) win.backToList()
        }
    }
}
