// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0
import Taos.Projects 1.0

// Decisions for this project: open ones first, then answered, expired, superseded and withdrawn.
// "Answer in Decisions" opens the Decisions app; answering is not built twice here.
Item {
    id: tab
    required property var context
    required property var board
    required property bool narrow
    required property bool mid
    required property bool active
    required property var startupArgs
    objectName: "decisionsTab"

    readonly property string state: engine.state
    readonly property bool showingList: narrow ? selectedId === "" : true
    readonly property bool showingDetail: !narrow || selectedId !== ""
    property string selectedId: ""
    property string filterState: "all"
    property string searchText: ""
    property var visibleRowsCache: []

    DecisionsEngine {
        id: engine
        objectName: "decisionsEngine"
        projectId: context && context.projectId ? context.projectId : ""
        active: tab.active && tab.visible
    }

    function stateLabel(s) {
        if (s === "pending") return qsTr("Open")
        if (s === "answered") return qsTr("Answered")
        if (s === "expired") return qsTr("Expired")
        if (s === "superseded") return qsTr("Superseded")
        if (s === "withdrawn") return qsTr("Withdrawn")
        return qsTr("Unknown")
    }
    function stateTone(s) {
        if (s === "pending") return "warning"
        if (s === "answered") return "success"
        return "neutral"
    }
    function timeLabel(ts) {
        if (!ts || ts <= 0) return qsTr("Unknown time")
        return Format.relativeTime(ts, Format.tick)
    }
    function noteCount(row) {
        const n = row && row.notes ? row.notes : []
        return n.length !== undefined ? n.length : 0
    }
    function notesText(row) {
        const n = row && row.notes ? row.notes : []
        const arr = (typeof n.length === "number") ? n : []
        const parts = []
        for (let i = 0; i < arr.length; i++) {
            const t = arr[i].text
            if (t) parts.push(t)
        }
        return parts.join("\n")
    }
    function matchesFilter(row) {
        if (filterState !== "all" && row.status !== filterState) return false
        if (searchText === "") return true
        const needle = searchText.toLowerCase()
        const hay = [row.question, row.agentHandle, row.answerText, row.status, notesText(row)].join(" ").toLowerCase()
        return hay.indexOf(needle) >= 0
    }
    function sameRows(a, b) {
        if (a.length !== b.length) return false
        for (let i = 0; i < a.length; i++) {
            if (JSON.stringify(a[i]) !== JSON.stringify(b[i])) return false
        }
        return true
    }
    function indexOfRow(id) {
        for (let i = 0; i < rowsModel.count; i++) {
            if (rowsModel.get(i).modelData.id === id) return i
        }
        return -1
    }
    // Brings the list's rows in line with "out" without handing the view a new model, so the scroll
    // position, the chosen row and the keyboard focus stay where they are.
    function syncRowsModel(out) {
        const had = tab.selectedId
        const before = had !== "" ? indexOfRow(had) : -1
        const focused = decisionList.activeFocus || hasFocusedRow()
        for (let i = rowsModel.count - 1; i >= 0; i--) {
            const id = rowsModel.get(i).modelData.id
            if (!out.some(r => r.id === id)) rowsModel.remove(i)
        }
        for (let i = 0; i < out.length; i++) {
            const at = indexOfRow(out[i].id)
            if (at < 0) {
                rowsModel.insert(i, { modelData: out[i] })
            } else {
                if (at !== i) rowsModel.move(at, i, 1)
                if (JSON.stringify(rowsModel.get(i).modelData) !== JSON.stringify(out[i]))
                    rowsModel.setProperty(i, "modelData", out[i])
            }
        }
        if (had !== "" && !out.some(r => r.id === had))
            selectedId = ""
        const now = selectedId !== "" ? indexOfRow(selectedId) : -1
        if (now >= 0) {
            decisionList.currentIndex = now
            if (before >= 0 && before !== now)
                decisionList.positionViewAtIndex(now, ListView.Contain)
            if (focused) {
                const item = decisionList.itemAtIndex(now)
                if (item) item.forceActiveFocus()
            }
        }
    }
    function hasFocusedRow() {
        for (let i = 0; i < rowsModel.count; i++) {
            const item = decisionList.itemAtIndex(i)
            if (item && item.activeFocus) return true
        }
        return false
    }
    function recomputeVisibleRows() {
        const out = []
        const m = engine.model
        for (let i = 0; i < m.count; i++) {
            const row = m.get(i)
            if (matchesFilter(row)) out.push(row)
        }
        // the same rows again change nothing at all
        if (sameRows(out, visibleRowsCache)) return
        visibleRowsCache = out
        syncRowsModel(out)
    }
    function selectedRow() {
        const v = visibleRowsCache
        for (let i = 0; i < v.length; i++) {
            if (v[i].id === selectedId) return v[i]
        }
        return null
    }
    function firstVisibleId() {
        return visibleRowsCache.length > 0 ? visibleRowsCache[0].id : ""
    }
    function openRow(id) { selectedId = id }
    function closeDetail() { selectedId = "" }
    function refresh() { engine.refresh() }
    // Closes or clears one thing and says whether it did: Escape is left alone when there was nothing to do.
    function handleEscape() {
        if (!tab.active)
            return false
        if (engine.actionError !== "") {
            engine.clearActionError()
            return true
        }
        if (narrow && selectedId !== "") {
            closeDetail()
            return true
        }
        if (searchInput.activeFocus && searchInput.text !== "") {
            searchInput.text = ""
            return true
        }
        if (stateFilter.popup && stateFilter.popup.visible) {
            stateFilter.popup.close()
            return true
        }
        return false
    }
    readonly property bool escapeClosesSomething: tab.active && (engine.actionError !== "" || (narrow && selectedId !== "")
        || (searchInput.activeFocus && searchInput.text !== "") || !!(stateFilter.popup && stateFilter.popup.visible))

    onFilterStateChanged: recomputeVisibleRows()
    onSearchTextChanged: recomputeVisibleRows()
    Connections {
        target: engine
        function onRevisionChanged() { tab.recomputeVisibleRows() }
        function onStateChanged() { tab.recomputeVisibleRows() }
    }
    Component.onCompleted: recomputeVisibleRows()

    Keys.onEscapePressed: function(event) { event.accepted = tab.handleEscape() }
    Shortcut {
        sequences: [StandardKey.Cancel]
        enabled: tab.escapeClosesSomething
        onActivated: tab.handleEscape()
    }

    ListModel {
        id: rowsModel
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: narrow ? 12 : 20
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            TaosText {
                objectName: "decisionsTitle"
                text: qsTr("Decisions")
                font.pixelSize: Look.heading - 2
                font.weight: Font.DemiBold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Chip {
                objectName: "decisionsCount"
                visible: engine.state === "ready"
                text: qsTr("%1").arg(tab.visibleRowsCache.length)
                accessibleName: qsTr("%1 decisions").arg(tab.visibleRowsCache.length)
            }
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "decisionsRefresh"
                compact: !tab.narrow
                variant: "ghost"
                glyph: "refresh"
                text: narrow ? "" : qsTr("Refresh")
                accessibleName: qsTr("Refresh decisions")
                Layout.minimumHeight: 44
                Layout.minimumWidth: narrow ? 44 : 0
                onClicked: tab.refresh()
            }
        }

        TaosText {
            objectName: "decisionsLimitNotice"
            visible: engine.limitReached
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Look.textSecondary
            font.pixelSize: Look.small
            text: qsTr("Showing the 200 most recent decisions for this project. Some older ones may not be shown.")
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            TaosCombo {
                id: stateFilter
                objectName: "decisionsStateFilter"
                Layout.preferredWidth: narrow ? 160 : 180
                Layout.preferredHeight: narrow ? 44 : 34
                Layout.minimumHeight: 44
                accessibleName: qsTr("Filter by state")
                model: [
                    { value: "all", label: qsTr("All states") },
                    { value: "pending", label: qsTr("Open") },
                    { value: "answered", label: qsTr("Answered") },
                    { value: "expired", label: qsTr("Expired") },
                    { value: "superseded", label: qsTr("Superseded") },
                    { value: "withdrawn", label: qsTr("Withdrawn") }
                ]
                textRole: "label"
                valueRole: "value"
                onActivated: tab.filterState = currentValue
                Component.onCompleted: currentIndex = 0
            }
            SearchField {
                id: searchInput
                objectName: "decisionsSearch"
                Layout.fillWidth: true
                Layout.minimumHeight: 44
                Layout.minimumWidth: narrow ? 0 : 240
                placeholderText: qsTr("Filter decisions")
                accessibleName: qsTr("Filter decisions")
                onTextChanged: tab.searchText = text
            }
        }

        // Action error (launch failure)
        Rectangle {
            objectName: "decisionsActionError"
            visible: engine.actionError !== ""
            Layout.fillWidth: true
            radius: Look.radiusControl
            color: Look.tint(Look.danger, 0.12)
            border.width: 1
            border.color: Look.tint(Look.danger, 0.35)
            implicitHeight: actionErrRow.implicitHeight + 16
            Accessible.ignored: false
            Accessible.role: Accessible.AlertMessage
            Accessible.name: engine.actionError
            RowLayout {
                id: actionErrRow
                anchors.fill: parent
                anchors.margins: 8
                spacing: 8
                TaosText {
                    Layout.fillWidth: true
                    text: engine.actionError
                    color: Look.danger
                    wrapMode: Text.Wrap
                    font.pixelSize: Look.small
                }
                TaosButton {
                    objectName: "decisionsActionErrorDismiss"
                    compact: !tab.narrow
                    variant: "ghost"
                    glyph: "x"
                    accessibleName: qsTr("Dismiss message")
                    Layout.minimumHeight: 44
                    Layout.minimumWidth: 44
                    onClicked: engine.clearActionError()
                }
            }
        }

        // A refresh that failed while rows are shown: one short line, the rows stay
        Rectangle {
            objectName: "decisionsRefreshNoticeBox"
            visible: engine.refreshError !== "" && engine.state === "ready"
            Layout.fillWidth: true
            radius: Look.radiusControl
            color: Look.tint(Look.warning, 0.12)
            border.width: 1
            border.color: Look.tint(Look.warning, 0.35)
            implicitHeight: refreshNoticeText.implicitHeight + 16
            Accessible.ignored: false
            Accessible.role: Accessible.AlertMessage
            Accessible.name: refreshNoticeText.text
            TaosText {
                id: refreshNoticeText
                objectName: "decisionsRefreshNotice"
                anchors.fill: parent
                anchors.margins: 8
                text: engine.refreshError
                color: Look.text
                wrapMode: Text.Wrap
                font.pixelSize: Look.small
            }
        }

        // Main content
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Loading
            ColumnLayout {
                anchors.fill: parent
                visible: engine.state === "loading"
                spacing: 10
                Repeater {
                    model: 4
                    delegate: Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 72; radius: Look.radiusRow }
                }
                Item { Layout.fillHeight: true }
            }

            // Error
            ColumnLayout {
                anchors.centerIn: parent
                visible: engine.state === "error"
                spacing: 12
                width: Math.min(parent.width - 24, 420)
                EmptyState {
                    Layout.alignment: Qt.AlignHCenter
                    glyph: "alert"
                    tone: "error"
                    title: qsTr("Could not load decisions")
                    detail: engine.errorText !== "" ? engine.errorText : qsTr("Could not load decisions. Try again in a moment.")
                }
                TaosButton {
                    objectName: "decisionsRetry"
                    Layout.alignment: Qt.AlignHCenter
                    text: qsTr("Try again")
                    glyph: "refresh"
                    onClicked: tab.refresh()
                }
            }

            // Refused
            EmptyState {
                anchors.centerIn: parent
                visible: engine.state === "refused"
                glyph: "lock"
                tone: "warning"
                title: qsTr("You do not have access")
                detail: engine.errorText !== "" ? engine.errorText : qsTr("You do not have access to this project's decisions.")
            }

            // Empty (no decisions at all)
            EmptyState {
                anchors.centerIn: parent
                visible: engine.state === "empty" && searchText === "" && filterState === "all"
                glyph: "check-circle"
                title: qsTr("No decisions yet")
                detail: qsTr("When an agent asks for a decision about this project, it will appear here.")
            }

            // Empty (filter/search result)
            EmptyState {
                anchors.centerIn: parent
                visible: (engine.state === "ready" || (engine.state === "empty" && (searchText !== "" || filterState !== "all"))) && tab.visibleRowsCache.length === 0 && (searchText !== "" || filterState !== "all")
                glyph: "search"
                title: qsTr("No matching decisions")
                detail: qsTr("Try a different state or search.")
            }

            // Ready list + detail
            RowLayout {
                anchors.fill: parent
                spacing: 12
                visible: engine.state === "ready" && tab.visibleRowsCache.length > 0

                // List
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: narrow ? parent.width : Math.max(320, parent.width * 0.45)
                    visible: tab.showingList
                    spacing: 8

                        C.ScrollView {
                            id: listScroll
                            objectName: "decisionsList"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            C.ScrollBar.horizontal.policy: C.ScrollBar.AlwaysOff
                            C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded }

                        ListView {
                            id: decisionList
                            objectName: "decisionsListView"
                            width: listScroll.availableWidth
                            // the list scrolls itself, so the arrow keys can bring a row into view
                            height: listScroll.availableHeight
                            model: rowsModel
                            spacing: 8
                            boundsBehavior: Flickable.StopAtBounds
                            currentIndex: -1
                            // the current row follows the chosen decision, also after a click
                            readonly property int chosenIndex: tab.indexOfRow(tab.selectedId)
                            onChosenIndexChanged: if (chosenIndex >= 0) currentIndex = chosenIndex
                            Accessible.role: Accessible.List
                            Accessible.name: qsTr("Decisions")
                            function moveChoice(step) {
                                const n = rowsModel.count
                                if (n === 0)
                                    return
                                let from = currentIndex
                                if (!tab.narrow && chosenIndex >= 0) {
                                    from = chosenIndex
                                } else if (from < 0) {
                                    // nothing chosen yet: start from the row that has the focus
                                    for (let i = 0; i < n; i++) {
                                        const it = itemAtIndex(i)
                                        if (it && it.activeFocus) {
                                            from = i
                                            break
                                        }
                                    }
                                }
                                let next = from < 0 ? (step > 0 ? 0 : n - 1) : from + step
                                next = Math.max(0, Math.min(n - 1, next))
                                currentIndex = next
                                positionViewAtIndex(next, ListView.Contain)
                                const item = itemAtIndex(next)
                                if (item)
                                    item.forceActiveFocus()
                                // on a phone the list is the page: the arrows move the focus, and Enter opens
                                if (!tab.narrow)
                                    tab.selectedId = rowsModel.get(next).modelData.id
                            }
                            Keys.onUpPressed: function(event) { moveChoice(-1); event.accepted = true }
                            Keys.onDownPressed: function(event) { moveChoice(1); event.accepted = true }

                            delegate: DecisionRow {
                                required property var modelData
                                width: ListView.view ? ListView.view.width : 320
                                decision: modelData
                                selected: tab.selectedId === modelData.id
                                narrow: tab.narrow
                                onOpened: tab.openRow(modelData.id)
                            }
                        }
                    }
                }

                // Detail
                Rectangle {
                    id: detailPane
                    objectName: "decisionsDetailPane"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: narrow ? parent.width : Math.max(320, parent.width * 0.55)
                    visible: tab.showingDetail
                    radius: Look.radiusCard
                    color: Look.card
                    border.width: 1
                    border.color: Look.hairline

                    property var row: tab.selectedRow()

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 14
                        spacing: 10
                        visible: !detailPane.row

                        Item { Layout.fillHeight: true }
                        EmptyState {
                            Layout.alignment: Qt.AlignHCenter | Qt.AlignVCenter
                            Layout.fillWidth: true
                            glyph: "check-circle"
                            title: qsTr("Select a decision")
                            detail: qsTr("Choose a decision from the list to see its details.")
                        }
                        Item { Layout.fillHeight: true }
                    }

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 14
                        spacing: 10
                        visible: !!detailPane.row

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            TaosButton {
                                objectName: "decisionsBack"
                                visible: tab.narrow
                                compact: !tab.narrow
                                variant: "ghost"
                                glyph: "arrow-left"
                                text: qsTr("Back")
                                accessibleName: qsTr("Back to list")
                                Layout.minimumHeight: 44
                                Layout.minimumWidth: 44
                                onClicked: tab.closeDetail()
                            }
                            Item { Layout.fillWidth: true }
                            TaosButton {
                                objectName: "decisionsOpenInApp"
                                visible: !!detailPane.row && detailPane.row.status === "pending"
                                variant: "primary"
                                glyph: "external"
                                text: qsTr("Answer in Decisions")
                                accessibleName: qsTr("Answer in Decisions app")
                                onClicked: engine.openInDecisions()
                            }
                        }

                        Flickable {
                            id: detailFlick
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            contentWidth: width
                            contentHeight: detailCol.implicitHeight
                            boundsBehavior: Flickable.StopAtBounds
                            C.ScrollBar.vertical: C.ScrollBar { policy: C.ScrollBar.AsNeeded; interactive: Look.phoneRoom(Window.width) ? false : undefined }

                            ColumnLayout {
                                id: detailCol
                                width: detailFlick.width
                                spacing: 10

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 6
                                    Chip {
                                        visible: !!detailPane.row
                                        text: detailPane.row ? (detailPane.row.agentHandle || qsTr("Unknown")) : ""
                                        tone: "accent"
                                        accessibleName: qsTr("Asked by %1").arg(detailPane.row ? (detailPane.row.agentHandle || qsTr("Unknown")) : "")
                                    }
                                    Chip {
                                        visible: !!detailPane.row
                                        text: detailPane.row ? tab.stateLabel(detailPane.row.status) : ""
                                        tone: detailPane.row ? tab.stateTone(detailPane.row.status) : "neutral"
                                        accessibleName: qsTr("State: %1").arg(detailPane.row ? tab.stateLabel(detailPane.row.status) : "")
                                    }
                                    Item { Layout.fillWidth: true }
                                    TaosText {
                                        visible: !!detailPane.row
                                        text: detailPane.row ? tab.timeLabel(detailPane.row.stamp || detailPane.row.createdAt) : ""
                                        font.pixelSize: Look.small
                                        color: Look.textTertiary
                                    }
                                }

                                TaosText {
                                    objectName: "decisionQuestion"
                                    Layout.fillWidth: true
                                    text: detailPane.row ? (detailPane.row.question || qsTr("No question")) : ""
                                    wrapMode: Text.Wrap
                                    font.pixelSize: Look.bodyLarge
                                    font.weight: Font.DemiBold
                                    Accessible.ignored: false
                                    Accessible.role: Accessible.StaticText
                                    Accessible.name: text
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    radius: Look.radiusControl
                                    color: Look.field
                                    border.width: 1
                                    border.color: Look.hairline
                                    implicitHeight: answerCol.implicitHeight + 16

                                    ColumnLayout {
                                        id: answerCol
                                        anchors.fill: parent
                                        anchors.margins: 8
                                        spacing: 4
                                        TaosText {
                                            text: qsTr("Answer")
                                            font.pixelSize: Look.small
                                            font.weight: Font.DemiBold
                                            color: Look.textSecondary
                                        }
                                        TaosText {
                                            objectName: "decisionAnswer"
                                            Layout.fillWidth: true
                                            wrapMode: Text.Wrap
                                            text: {
                                                if (!detailPane.row) return ""
                                                if (detailPane.row.answerText && detailPane.row.answerText !== "") return detailPane.row.answerText
                                                if (detailPane.row.status === "pending") return qsTr("No answer yet.")
                                                if (detailPane.row.status === "withdrawn") return qsTr("Withdrawn.")
                                                if (detailPane.row.status === "expired") return qsTr("This decision expired without an answer.")
                                                if (detailPane.row.status === "superseded") return qsTr("Superseded by a newer decision.")
                                                return qsTr("No answer recorded.")
                                            }
                                            color: (detailPane.row && detailPane.row.answerText) ? Look.text : Look.textSecondary
                                            font.pixelSize: Look.body
                                        }
                                    }
                                }

                                Rectangle {
                                    visible: !!detailPane.row && detailPane.row.status === "withdrawn" && (detailPane.row.withdrawReason || detailPane.row.withdrawnBy)
                                    Layout.fillWidth: true
                                    radius: Look.radiusControl
                                    color: Look.field
                                    border.width: 1
                                    border.color: Look.hairline
                                    implicitHeight: withdrawnCol.implicitHeight + 16
                                    ColumnLayout {
                                        id: withdrawnCol
                                        anchors.fill: parent
                                        anchors.margins: 8
                                        spacing: 4
                                        TaosText {
                                            text: qsTr("Withdrawn")
                                            font.pixelSize: Look.small
                                            font.weight: Font.DemiBold
                                            color: Look.textSecondary
                                        }
                                        TaosText {
                                            Layout.fillWidth: true
                                            wrapMode: Text.Wrap
                                            color: Look.textSecondary
                                            font.pixelSize: Look.body
                                            text: {
                                                if (!detailPane.row) return ""
                                                const who = detailPane.row.withdrawnBy || qsTr("Unknown")
                                                const reason = detailPane.row.withdrawReason || ""
                                                return reason !== "" ? qsTr("%1: %2").arg(who).arg(reason) : who
                                            }
                                        }
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 6
                                    visible: !!detailPane.row
                                    TaosText {
                                        text: qsTr("Notes")
                                        font.pixelSize: Look.small
                                        font.weight: Font.DemiBold
                                        color: Look.textSecondary
                                    }
                                    TaosText {
                                        visible: !detailPane.row || tab.noteCount(detailPane.row) === 0
                                        text: qsTr("No notes.")
                                        font.pixelSize: Look.small
                                        color: Look.textTertiary
                                    }
                                    Repeater {
                                        model: detailPane.row ? (detailPane.row.notes || []) : []
                                        delegate: Rectangle {
                                            required property var modelData
                                            Layout.fillWidth: true
                                            radius: Look.radiusControl
                                            color: Look.field
                                            border.width: 1
                                            border.color: Look.hairline
                                            implicitHeight: noteText.implicitHeight + 16
                                            TaosText {
                                                id: noteText
                                                anchors.fill: parent
                                                anchors.margins: 8
                                                wrapMode: Text.Wrap
                                                text: (modelData.author ? (modelData.author + ": ") : "") + (modelData.text || "")
                                                font.pixelSize: Look.small
                                                color: Look.textSecondary
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
