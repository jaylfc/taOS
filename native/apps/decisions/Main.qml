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
    width: 640
    height: 760
    minimumWidth: 420
    minimumHeight: 460
    title: qsTr("Decisions")
    objectName: "decisionsWindow"

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    property int tab: 0                         // 0 pending, 1 archive, 2 withdrawn
    property bool pendingLoaded: false
    readonly property int pendingCount: pendingQ.model.count
    readonly property int accessCount: accessQ.model.count
    readonly property int scopeCount: scopeQ.model.count
    readonly property bool stale: signedIn && pendingLoaded && !pendingQ.live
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
    function reveal() {
        if (wantItem === "" && wantKind === "") return
        let found = null
        for (let i = 0; i < decisionRepeater.count; i++) {
            const card = decisionRepeater.itemAt(i)
            const match = !!card && (card.model.id === wantItem || (wantKind !== "" && !!card.model.metadata && card.model.metadata.kind === wantKind))
            if (match && (!found || card.model.created_at > found.model.created_at)) found = card
        }
        if (!found) return
        wantItem = wantKind = ""
        for (let i = 0; i < decisionRepeater.count; i++) if (decisionRepeater.itemAt(i)) decisionRepeater.itemAt(i).revealed = false
        found.revealed = true
        found.forceActiveFocus(Qt.OtherFocusReason)    // the card, never a button: Return must not approve by accident
        const top = found.mapToItem(pendingCol, 0, 0).y
        pendingFlick.contentY = Math.max(0, Math.min(top, pendingCol.implicitHeight + 28 - pendingFlick.height))
    }

    function refreshAll() {
        pendingQ.refresh(); accessQ.refresh(); scopeQ.refresh()
        if (tab === 1) answeredQ.refresh()
        if (tab === 2) withdrawnQ.refresh()
    }
    onActiveChanged: if (active && signedIn) refreshAll()      // silent refresh on window focus

    LiveQuery {
        id: pendingQ
        objectName: "pendingQuery"
        op: "decisions.list"
        args: ({ status: "pending" })
        eventKinds: win.decisionKinds
        roles: win.decisionRoles
        running: win.signedIn
        onLoaded: { win.pendingLoaded = true; Qt.callLater(win.reveal) }    // after the cards exist
    }
    LiveQuery {
        id: answeredQ
        objectName: "answeredQuery"
        op: "decisions.list"
        args: ({ status: "answered" })
        eventKinds: win.decisionKinds
        roles: win.decisionRoles
        running: win.signedIn && win.tab === 1
    }
    LiveQuery {
        id: withdrawnQ
        objectName: "withdrawnQuery"
        op: "decisions.list"
        args: ({ status: "withdrawn" })
        eventKinds: win.decisionKinds
        roles: win.decisionRoles
        running: win.signedIn && win.tab === 2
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
    }

    // After an answer the focus moves to the next pending card (the one now at the same place).
    property int focusAfterIndex: -1
    Connections {
        target: pendingQ
        function onLoaded() {
            if (win.focusAfterIndex < 0) return
            const i = Math.min(win.focusAfterIndex, decisionRepeater.count - 1)
            win.focusAfterIndex = -1
            Qt.callLater(() => { const it = i >= 0 ? decisionRepeater.itemAt(i) : null; if (it) it.focusFirst() })
        }
    }

    Backdrop { anchors.fill: parent }
    SignInForm { anchors.fill: parent; visible: !win.signedIn; appName: qsTr("Decisions") }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        visible: win.signedIn
        spacing: 0

        // ---- header and tabs ---------------------------------------------------------
        GlassPanel {
            Layout.fillWidth: true
            Layout.preferredHeight: head.implicitHeight + 28
            strong: true
            radius: 0
            edgeTop: false
            border.width: 0
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.hairline }
            ColumnLayout {
                id: head
                anchors { horizontalCenter: parent.horizontalCenter; verticalCenter: parent.verticalCenter }
                width: Math.min(parent.width - 32, Look.readWidth)
                spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Glyph { name: "inbox"; size: 18; color: Look.textSecondary }
                    TaosText {
                        text: qsTr("Decisions")
                        font.pixelSize: Look.heading - 2
                        font.weight: Font.DemiBold
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    Rectangle {
                        objectName: "pendingBadge"
                        visible: win.pendingCount > 0
                        implicitWidth: Math.max(20, badgeText.implicitWidth + 12)
                        height: 20; radius: 10
                        color: Look.raised
                        border.width: 1; border.color: Look.hairline
                        Accessible.role: Accessible.StaticText
                        Accessible.name: qsTr("%1 pending").arg(win.pendingCount)
                        TaosText { id: badgeText; anchors.centerIn: parent; text: win.pendingCount
                                   font.pixelSize: Look.caption; font.weight: Font.DemiBold; color: Look.text }
                    }
                    Item { Layout.fillWidth: true }
                    Chip {
                        objectName: "pausedChip"
                        visible: win.stale
                        text: qsTr("paused")
                        tone: "warning"
                        accessibleName: qsTr("live updates paused")
                    }
                }
                C.TabBar {
                    id: tabs
                    objectName: "tabBar"
                    Layout.fillWidth: true
                    currentIndex: win.tab
                    onCurrentIndexChanged: win.tab = currentIndex
                    background: Rectangle { radius: 9; color: Look.field; border.width: 1; border.color: Look.hairline }
                    spacing: 2
                    padding: 2
                    topInset: Look.phoneRoom(Window.width) ? (Look.minHit - 28) / 2 : 0
                    bottomInset: topInset
                    component SegTab: C.TabButton {
                        id: seg
                        readonly property real padY: Look.phoneRoom(Window.width) ? (Look.minHit - 28) / 2 : 0
                        implicitHeight: 28 + 2 * padY
                        topInset: padY; bottomInset: padY
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.role: Accessible.PageTab
                        Accessible.name: text
                        background: Rectangle {
                            radius: 7
                            color: seg.checked ? Look.raised : seg.hovered ? Look.hover : "transparent"
                            border.width: seg.visualFocus ? 2 : seg.checked ? 1 : 0
                            border.color: seg.visualFocus ? Look.focusRing : Look.glassStroke
                            Behavior on color { ColorAnimation { duration: Look.fast } }
                        }
                        contentItem: TaosText {
                            text: seg.text
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            font.pixelSize: Look.body
                            font.weight: seg.checked ? Font.DemiBold : Font.Medium
                            color: seg.checked ? Look.text : Look.textSecondary
                        }
                    }
                    SegTab { objectName: "tabPending"; text: win.pendingCount > 0 ? qsTr("Pending (%1)").arg(win.pendingCount) : qsTr("Pending") }
                    SegTab { objectName: "tabArchive"; text: qsTr("Archive") }
                    SegTab { objectName: "tabWithdrawn"; text: qsTr("Withdrawn") }
                }
            }
        }

        // ---- pages ---------------------------------------------------------------------
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: win.tab

            // Pending: access requests, scope requests, then decisions
            Item {
                Flickable {
                    id: pendingFlick
                    anchors.fill: parent
                    contentWidth: width
                    contentHeight: pendingCol.implicitHeight + 28
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar; opacity: parent.active ? 1 : 0 } }
                    visible: win.pendingCount + win.accessCount + win.scopeCount > 0
                    ColumnLayout {
                        id: pendingCol
                        objectName: "pendingColumn"
                        x: (pendingFlick.width - width) / 2; y: 14
                        width: Math.min(pendingFlick.width - 28, Look.readWidth)
                        spacing: 10

                        TaosText {
                            visible: win.accessCount > 0
                            text: qsTr("Access requests (%1)").arg(win.accessCount)
                            font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textSecondary
                            Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
                        }
                        Repeater {
                            id: accessRepeater
                            model: accessQ.model
                            delegate: RequestCards {
                                Layout.fillWidth: true
                                kind: "access"
                                onResolved: { accessQ.refresh(); pendingQ.refresh() }
                                onRefetchRequested: accessQ.refresh()    // another approver may have decided it
                            }
                        }
                        TaosText {
                            visible: win.scopeCount > 0
                            text: qsTr("Scope requests (%1)").arg(win.scopeCount)
                            font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textSecondary
                            Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
                        }
                        Repeater {
                            id: scopeRepeater
                            model: scopeQ.model
                            delegate: RequestCards {
                                Layout.fillWidth: true
                                kind: "scope"
                                onResolved: { scopeQ.refresh(); pendingQ.refresh() }
                                onRefetchRequested: scopeQ.refresh()
                            }
                        }
                        TaosText {
                            visible: win.pendingCount > 0 && (win.accessCount > 0 || win.scopeCount > 0)
                            text: qsTr("Questions (%1)").arg(win.pendingCount)
                            font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textSecondary
                            Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
                        }
                        Repeater {
                            id: decisionRepeater
                            objectName: "decisionRepeater"
                            model: pendingQ.model
                            delegate: DecisionCard {
                                required property int index
                                Layout.fillWidth: true
                                onAnswered: (id) => { win.focusAfterIndex = index; pendingQ.refresh() }
                                onChanged: pendingQ.refresh()
                            }
                        }
                    }
                }
                TaosText {
                    visible: !win.pendingLoaded && pendingQ.errorText === ""
                    anchors.centerIn: parent
                    text: qsTr("Loading...")
                    color: Look.textTertiary
                }
                EmptyState {
                    objectName: "emptyPending"
                    anchors.centerIn: parent
                    visible: win.pendingLoaded && win.pendingCount + win.accessCount + win.scopeCount === 0 && pendingQ.errorText === ""
                    glyph: "inbox"
                    title: qsTr("No decisions waiting on you.")
                    detail: qsTr("When an agent needs an answer or access, it appears here.")
                }
                ColumnLayout {
                    objectName: "errorState"
                    anchors.centerIn: parent
                    spacing: 12
                    visible: pendingQ.errorText !== "" && win.pendingCount + win.accessCount + win.scopeCount === 0
                    EmptyState { glyph: "alert"; tone: "error"; title: qsTr("Can't load decisions"); detail: pendingQ.errorText
                                 Layout.alignment: Qt.AlignHCenter }
                    TaosButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Try again"); glyph: "history"; onClicked: win.refreshAll() }
                }
                // a failed refresh never blanks the list: say so and keep what is there
                Rectangle {
                    visible: pendingQ.errorText !== "" && win.pendingCount > 0
                    anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 6 }
                    radius: 12; height: 24; width: staleNote.implicitWidth + 24
                    color: Look.tint(Look.warning, 0.2); border.width: 1; border.color: Look.tint(Look.warning, 0.4)
                    TaosText { id: staleNote; anchors.centerIn: parent; text: qsTr("Could not refresh. Showing the last list.")
                               font.pixelSize: Look.caption; color: Look.warning }
                }
            }

            // Archive
            Item {
                Flickable {
                    id: answeredFlick
                    objectName: "answeredList"
                    anchors.fill: parent
                    clip: true
                    readonly property int count: answeredRepeater.count
                    visible: count > 0
                    contentWidth: width
                    contentHeight: answeredCol.implicitHeight + 28
                    boundsBehavior: Flickable.StopAtBounds
                    C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar; opacity: parent.active ? 1 : 0 } }
                    ColumnLayout {
                        id: answeredCol
                        x: (answeredFlick.width - width) / 2; y: 14
                        width: Math.min(answeredFlick.width - 28, Look.readWidth)
                        spacing: 10
                        Repeater { id: answeredRepeater; model: answeredQ.model; delegate: ArchiveCard { Layout.fillWidth: true } }
                    }
                }
                EmptyState { objectName: "emptyArchive"; anchors.centerIn: parent
                             visible: answeredFlick.count === 0 && !answeredQ.loading
                             glyph: "check"; title: qsTr("No answered decisions yet.") }
            }

            // Withdrawn
            Item {
                Flickable {
                    id: withdrawnFlick
                    objectName: "withdrawnList"
                    anchors.fill: parent
                    clip: true
                    readonly property int count: withdrawnRepeater.count
                    visible: count > 0
                    contentWidth: width
                    contentHeight: withdrawnCol.implicitHeight + 28
                    boundsBehavior: Flickable.StopAtBounds
                    C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar; opacity: parent.active ? 1 : 0 } }
                    ColumnLayout {
                        id: withdrawnCol
                        x: (withdrawnFlick.width - width) / 2; y: 14
                        width: Math.min(withdrawnFlick.width - 28, Look.readWidth)
                        spacing: 10
                        Repeater { id: withdrawnRepeater; model: withdrawnQ.model; delegate: ArchiveCard { Layout.fillWidth: true } }
                    }
                }
                EmptyState { objectName: "emptyWithdrawn"; anchors.centerIn: parent
                             visible: withdrawnFlick.count === 0 && !withdrawnQ.loading
                             glyph: "x"; title: qsTr("No withdrawn decisions.") }
            }
        }
    }
}
