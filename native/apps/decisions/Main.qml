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
    readonly property int pendingCount: pendingQ.model.count
    readonly property int accessCount: accessQ.model.count
    readonly property int scopeCount: scopeQ.model.count
    readonly property int waitingCount: pendingCount + accessCount + scopeCount
    readonly property bool stale: signedIn && pendingLoaded && !pendingQ.live
    readonly property bool narrow: Look.isCompact(width)
    property string selectedKey: ""
    property bool userSelected: false
    property bool showEarlier: false
    property int earlierTab: 1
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
    Component.onCompleted: readArgs(Qt.application.arguments)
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
        const out = []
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
        const items = []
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
        const n = Math.min(5, items.length)
        for (let j = 0; j < n; j++) {
            const m = items[j]
            out.push({ key: "answered:" + m.id, kind: "answered", id: m.id,
                       name: agentNameFrom(m.from_agent), status: m.question || "",
                       time: shortTime(m.answered_at || (m.answer && m.answer.answered_at) || m.created_at),
                       glyph: "bot", person: false, personKey: m.from_agent || "" })
        }
        return out
    }

    readonly property var waiting: waitingRows()
    readonly property var answered: answeredRows()

    function waitingIndex(key) {
        for (let i = 0; i < waiting.length; i++)
            if (waiting[i].key === key) return i
        return -1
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

    function showSelected() {
        if (narrow) showEarlier = false
    }

    function backToList() {
        if (narrow) { showEarlier = false; selectedKey = "" }
    }

    function reveal() {
        if (wantItem === "" && wantKind === "") return
        let foundKey = ""
        let foundStamp = -1
        for (let i = 0; i < decisionRepeater.count; i++) {
            const card = decisionRepeater.itemAt(i)
            const match = !!card && (card.model.id === wantItem || (wantKind !== "" && !!card.model.metadata && card.model.metadata.kind === wantKind))
            if (match && (!foundKey || card.model.created_at > foundStamp)) {
                foundKey = decisionKey(card.model.id)
                foundStamp = card.model.created_at
            }
        }
        if (!foundKey) return
        wantItem = wantKind = ""
        selectedKey = foundKey
        userSelected = true
        showEarlier = false
        Qt.callLater(() => focusSelected())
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
        const rows = waiting
        if (rows.length === 0) {
            if (tab === 0 && !showEarlier && selectedKey.indexOf("answered:") !== 0) selectedKey = ""
            return
        }
        if (selectedKey === "" || !isWaitingKey(selectedKey)) {
            if (narrow) {
                if (!userSelected) selectedKey = ""
            } else {
                selectedKey = rows[0].key
            }
        }
    }

    onWaitingChanged: ensureSelection()
    onNarrowChanged: ensureSelection()
    Component.onCompleted: ensureSelection()

    function openRow(key) {
        if (key === "") return
        if (key.indexOf("answered:") === 0) {
            selectedKey = key
            userSelected = true
            showEarlier = false
            tab = 0
            return
        }
        selectedKey = key
        userSelected = true
        showEarlier = false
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
        pendingQ.refresh(); accessQ.refresh(); scopeQ.refresh(); answeredQ.refresh()
        if (tab === 2 || (showEarlier && earlierTab === 2)) withdrawnQ.refresh()
    }
    onActiveChanged: if (active && signedIn) refreshAll()      // silent refresh on window focus
    onTabChanged: {
        if (tab === 1 || tab === 2) { showEarlier = true; earlierTab = tab }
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
        onLoaded: { win.pendingLoaded = true; Qt.callLater(win.reveal); Qt.callLater(win.ensureSelection) }
    }
    LiveQuery {
        id: answeredQ
        objectName: "answeredQuery"
        op: "decisions.list"
        args: ({ status: "answered" })
        eventKinds: win.decisionKinds
        roles: win.decisionRoles
        running: win.signedIn
    }
    LiveQuery {
        id: withdrawnQ
        objectName: "withdrawnQuery"
        op: "decisions.list"
        args: ({ status: "withdrawn" })
        eventKinds: win.decisionKinds
        roles: win.decisionRoles
        running: win.signedIn && (win.tab === 2 || (win.showEarlier && win.earlierTab === 2))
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
        onLoaded: Qt.callLater(win.ensureSelection)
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
        onLoaded: Qt.callLater(win.ensureSelection)
    }

    // After an answer the focus moves to the next pending card (the one now at the same place).
    property int focusAfterIndex: -1
    property bool focusAfterBack: false
    Connections {
        target: pendingQ
        function onLoaded() {
            if (win.focusAfterIndex < 0) return
            const rows = win.waitingRows()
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
    }
    Connections {
        target: accessQ
        function onLoaded() { Qt.callLater(win.ensureSelection) }
    }
    Connections {
        target: scopeQ
        function onLoaded() { Qt.callLater(win.ensureSelection) }
    }

    function afterResolved(kind) {
        const rows = waiting
        let idx = -1
        for (let i = 0; i < rows.length; i++) {
            if (rows[i].kind === kind) { idx = i; break }
        }
        // find current selected index
        const cur = waitingIndex(selectedKey)
        const nextIndex = cur >= 0 ? cur : 0
        focusAfterIndex = nextIndex
        focusAfterBack = narrow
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
            selectedKey: win.selectedKey
            onRowChosen: (key) => win.openRow(key)
            onEarlierRequested: {
                win.showEarlier = true
                win.tab = win.earlierTab
                if (win.earlierTab === 1) answeredQ.refresh()
                if (win.earlierTab === 2) withdrawnQ.refresh()
            }
            // pendingBadge lives in side header area as count marker for tests
            Rectangle {
                id: pendingBadge
                objectName: "pendingBadge"
                visible: win.waitingCount > 0
                anchors.top: parent.top
                anchors.right: parent.right
                anchors.topMargin: 14
                anchors.rightMargin: 52
                implicitWidth: Math.max(20, badgeText.implicitWidth + 12)
                height: 20
                radius: 10
                color: Look.raised
                border.width: 1
                border.color: Look.hairline
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("%1 pending").arg(win.waitingCount)
                TaosText {
                    id: badgeText
                    anchors.centerIn: parent
                    text: String(win.waitingCount)
                    font.pixelSize: Look.caption
                    font.weight: Font.DemiBold
                    color: Look.text
                }
            }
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
                    visible: win.narrow && !win.showEarlier && win.selectedKey !== "" && win.selectedKey.indexOf("answered:") !== 0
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
                    visible: win.showEarlier
                    spacing: 12
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        RoundButton {
                            visible: win.narrow
                            glyph: "chevron-left"
                            accessibleName: qsTr("Back to Decisions")
                            onClicked: { win.showEarlier = false; if (win.narrow) win.selectedKey = "" }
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
                        currentId: win.earlierTab === 2 ? "withdrawn" : "answered"
                        onActivated: (id) => {
                            if (id === "withdrawn") { win.earlierTab = 2; win.tab = 2; withdrawnQ.refresh() }
                            else { win.earlierTab = 1; win.tab = 1; answeredQ.refresh() }
                        }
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
                        visible: !win.showEarlier && !win.narrow && win.waitingCount === 0 && win.pendingLoaded && pendingQ.errorText === "" && win.selectedKey.indexOf("answered:") !== 0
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
                                    x: Math.max(36, (parent.width - width) / 2)
                                    width: Math.min(parent.width - 72, 660)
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
                                            readonly property var item: accessCard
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
                                            readonly property var item: scopeCard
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
                                            Layout.fillWidth: true
                                            visible: win.selectedKey === key && !win.showEarlier
                                            implicitHeight: visible ? decisionCard.implicitHeight : 0

                                            DecisionCard {
                                                id: decisionCard
                                                width: parent.width
                                                model: decisionSlot.modelData
                                                closable: win.narrow
                                                onAnswered: (id) => {
                                                    win.focusAfterIndex = win.waitingIndex(win.selectedKey)
                                                    win.focusAfterBack = win.narrow
                                                    pendingQ.refresh()
                                                }
                                                onChanged: pendingQ.refresh()
                                                onClosed: win.backToList()
                                            }
                                        }
                                    }

                                    // Selected answered item
                                    Repeater {
                                        id: answeredDetailRepeater
                                        model: answeredQ.model
                                        delegate: Item {
                                            id: answeredSlot
                                            required property var modelData
                                            readonly property string key: "answered:" + modelData.id
                                            Layout.fillWidth: true
                                            visible: win.selectedKey === key && !win.showEarlier
                                            implicitHeight: visible ? answeredCard.implicitHeight : 0
                                            ArchiveCard {
                                                id: answeredCard
                                                width: parent.width
                                                model: answeredSlot.modelData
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
                            visible: win.earlierTab === 1 && count > 0
                            contentWidth: width
                            contentHeight: answeredCol.implicitHeight + 28
                            boundsBehavior: Flickable.StopAtBounds
                            C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar; opacity: parent.active ? 1 : 0 } }
                            ColumnLayout {
                                id: answeredCol
                                x: (answeredFlick.width - width) / 2; y: 14
                                width: Math.min(answeredFlick.width - 72, 660)
                                spacing: 10
                                Repeater { id: answeredRepeater; model: answeredQ.model; delegate: ArchiveCard { Layout.fillWidth: true } }
                            }
                        }
                        EmptyState { objectName: "emptyArchive"; anchors.centerIn: parent
                                     visible: win.earlierTab === 1 && answeredRepeater.count === 0 && !answeredQ.loading
                                     glyph: "check"; title: qsTr("No answered decisions yet.") }

                        Flickable {
                            id: withdrawnFlick
                            objectName: "withdrawnList"
                            anchors.fill: parent
                            clip: true
                            readonly property int count: withdrawnRepeater.count
                            visible: win.earlierTab === 2 && count > 0
                            contentWidth: width
                            contentHeight: withdrawnCol.implicitHeight + 28
                            boundsBehavior: Flickable.StopAtBounds
                            C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar; opacity: parent.active ? 1 : 0 } }
                            ColumnLayout {
                                id: withdrawnCol
                                x: (withdrawnFlick.width - width) / 2; y: 14
                                width: Math.min(withdrawnFlick.width - 72, 660)
                                spacing: 10
                                Repeater { id: withdrawnRepeater; model: withdrawnQ.model; delegate: ArchiveCard { Layout.fillWidth: true } }
                            }
                        }
                        EmptyState { objectName: "emptyWithdrawn"; anchors.centerIn: parent
                                     visible: win.earlierTab === 2 && withdrawnRepeater.count === 0 && !withdrawnQ.loading
                                     glyph: "x"; title: qsTr("No withdrawn decisions.") }
                    }
                }
            }
        }
    }

    // Keyboard navigation
    Shortcut {
        sequences: ["Up"]
        enabled: win.signedIn && !win.showEarlier
        onActivated: win.moveSelection(-1)
    }
    Shortcut {
        sequences: ["Down"]
        enabled: win.signedIn && !win.showEarlier
        onActivated: win.moveSelection(1)
    }
    Shortcut {
        sequences: ["Return", "Enter"]
        enabled: win.signedIn && !win.showEarlier
        onActivated: {
            if (win.selectedKey !== "") win.openRow(win.selectedKey)
        }
    }
    Shortcut {
        sequences: ["Escape"]
        enabled: win.signedIn
        onActivated: {
            if (win.narrow && (win.selectedKey !== "" || win.showEarlier)) {
                if (win.showEarlier) { win.showEarlier = false; win.tab = 0 }
                win.backToList()
            }
        }
    }
}
