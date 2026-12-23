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
        if (s === "expired") return "neutral"
        if (s === "superseded") return "neutral"
        if (s === "withdrawn") return "neutral"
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
    function visibleRows() {
        const out = []
        const m = engine.model
        for (let i = 0; i < m.count; i++) {
            const row = m.get(i)
            if (matchesFilter(row)) out.push(row)
        }
        return out
    }
    function selectedRow() {
        const m = engine.model
        for (let i = 0; i < m.count; i++) {
            const row = m.get(i)
            if (row.id === selectedId) return row
        }
        const v = visibleRows()
        return v.length > 0 ? v[0] : null
    }
    function firstVisibleId() {
        const v = visibleRows()
        return v.length > 0 ? v[0].id : ""
    }
    function openRow(id) { selectedId = id }
    function closeDetail() { selectedId = "" }
    function refresh() { engine.refresh() }

    // Keep selection valid when filter/data changes.
    onFilterStateChanged: {
        const v = visibleRows()
        if (selectedId !== "" && !v.some(r => r.id === selectedId))
            selectedId = ""
    }
    onSearchTextChanged: {
        const v = visibleRows()
        if (selectedId !== "" && !v.some(r => r.id === selectedId))
            selectedId = ""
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
                text: qsTr("%1").arg(visibleRows().length)
                accessibleName: qsTr("%1 decisions").arg(visibleRows().length)
            }
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "decisionsRefresh"
                compact: true
                variant: "ghost"
                glyph: "refresh-cw"
                text: narrow ? "" : qsTr("Refresh")
                accessibleName: qsTr("Refresh decisions")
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
            C.ComboBox {
                id: stateFilter
                objectName: "decisionsStateFilter"
                Layout.preferredWidth: narrow ? 140 : 180
                Layout.preferredHeight: 34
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
                Accessible.role: Accessible.ComboBox
                Accessible.name: qsTr("Filter by state")
                onActivated: tab.filterState = currentValue
                Component.onCompleted: currentIndex = 0
                background: Rectangle {
                    radius: Look.radiusControl
                    color: Look.field
                    border.width: stateFilter.visualFocus ? 2 : 1
                    border.color: stateFilter.visualFocus ? Look.focusRing : Look.hairline
                }
                contentItem: TaosText {
                    leftPadding: 10; rightPadding: 24
                    verticalAlignment: Text.AlignVCenter
                    text: stateFilter.displayText
                    elide: Text.ElideRight
                    font.pixelSize: Look.body
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                radius: Look.radiusControl
                color: Look.field
                border.width: searchInput.activeFocus ? 2 : 1
                border.color: searchInput.activeFocus ? Look.focusRing : Look.hairline
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    spacing: 6
                    Glyph { name: "search"; size: 14; stroke: 1.8; color: Look.textSecondary }
                    C.TextField {
                        id: searchInput
                        objectName: "decisionsSearch"
                        Layout.fillWidth: true
                        placeholderText: qsTr("Filter decisions")
                        color: Look.text
                        placeholderTextColor: Look.textTertiary
                        selectionColor: Look.accent
                        selectedTextColor: Look.accentText
                        background: null
                        font.pixelSize: Look.body
                        Accessible.role: Accessible.EditableText
                        Accessible.name: qsTr("Filter decisions")
                        onTextChanged: tab.searchText = text
                    }
                }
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
                    compact: true
                    variant: "ghost"
                    glyph: "x"
                    accessibleName: qsTr("Dismiss message")
                    onClicked: engine.clearActionError()
                }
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
                    delegate: Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 72; radius: Look.radiusPanel }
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
                    detail: engine.errorText !== "" ? engine.errorText : qsTr("Something went wrong.")
                }
                TaosButton {
                    objectName: "decisionsRetry"
                    Layout.alignment: Qt.AlignHCenter
                    text: qsTr("Try again")
                    glyph: "refresh-cw"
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
                visible: (engine.state === "ready" || (engine.state === "empty" && (searchText !== "" || filterState !== "all"))) && visibleRows().length === 0 && (searchText !== "" || filterState !== "all")
                glyph: "search"
                title: qsTr("No matching decisions")
                detail: qsTr("Try a different state or search.")
            }

            // Ready list + detail
            RowLayout {
                anchors.fill: parent
                spacing: 12
                visible: engine.state === "ready" && visibleRows().length > 0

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

                        ListView {
                            id: decisionList
                            objectName: "decisionsListView"
                            width: listScroll.availableWidth
                            model: {
                                // rebuild on filter/search/model changes
                                tab.searchText; tab.filterState; engine.model.count; engine.state
                                return tab.visibleRows()
                            }
                            spacing: 8
                            boundsBehavior: Flickable.StopAtBounds
                            currentIndex: -1
                            Accessible.role: Accessible.List
                            Accessible.name: qsTr("Decisions")

                            delegate: Rectangle {
                                id: rowDelegate
                                required property var modelData
                                required property int index
                                width: ListView.view ? ListView.view.width : 320
                                implicitHeight: rowCol.implicitHeight + 20
                                radius: Look.radiusPanel
                                color: rowMouse.containsMouse ? Look.hover : (tab.selectedId === modelData.id ? Look.raised : Look.card)
                                border.width: rowDelegate.activeFocus ? 2 : 1
                                border.color: rowDelegate.activeFocus ? Look.focusRing : (tab.selectedId === modelData.id ? Look.accent : Look.hairline)
                                objectName: "decisionRow-" + (modelData.id || index)
                                Accessible.role: Accessible.ListItem
                                Accessible.name: tab.stateLabel(modelData.status) + ". " + (modelData.agentHandle || qsTr("Unknown")) + ". " + (modelData.question || qsTr("No question"))
                                Accessible.description: modelData.answerText ? qsTr("Answer: %1").arg(modelData.answerText) : qsTr("No answer yet")
                                focusPolicy: Qt.StrongFocus
                                activeFocusOnTab: true
                                Keys.onReturnPressed: tab.openRow(modelData.id)
                                Keys.onEnterPressed: tab.openRow(modelData.id)
                                Keys.onSpacePressed: tab.openRow(modelData.id)

                                ColumnLayout {
                                    id: rowCol
                                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
                                    spacing: 6
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 6
                                        Chip {
                                            text: modelData.agentHandle || qsTr("Unknown")
                                            tone: "accent"
                                            accessibleName: qsTr("Asked by %1").arg(modelData.agentHandle || qsTr("Unknown"))
                                        }
                                        Chip {
                                            text: tab.stateLabel(modelData.status)
                                            tone: tab.stateTone(modelData.status)
                                            accessibleName: qsTr("State: %1").arg(tab.stateLabel(modelData.status))
                                        }
                                        Item { Layout.fillWidth: true }
                                        TaosText {
                                            text: tab.timeLabel(modelData.stamp || modelData.createdAt)
                                            font.pixelSize: Look.caption
                                            color: Look.textTertiary
                                        }
                                    }
                                    TaosText {
                                        Layout.fillWidth: true
                                        text: modelData.question || qsTr("No question")
                                        wrapMode: Text.Wrap
                                        maximumLineCount: narrow ? 3 : 2
                                        elide: Text.ElideRight
                                        font.pixelSize: Look.body
                                        font.weight: Font.Medium
                                    }
                                    TaosText {
                                        Layout.fillWidth: true
                                        visible: modelData.answerText !== ""
                                        text: qsTr("Answer: %1").arg(modelData.answerText)
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 2
                                        elide: Text.ElideRight
                                        font.pixelSize: Look.small
                                        color: Look.textSecondary
                                    }
                                    TaosText {
                                        visible: modelData.status === "pending"
                                        text: qsTr("No answer yet")
                                        font.pixelSize: Look.small
                                        color: Look.textTertiary
                                    }
                                }
                                MouseArea {
                                    id: rowMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    onClicked: { rowDelegate.forceActiveFocus(); tab.openRow(modelData.id) }
                                }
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
                    radius: Look.radiusPanel
                    color: Look.card
                    border.width: 1
                    border.color: Look.hairline

                    property var row: tab.selectedRow()

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 14
                        spacing: 10
                        visible: !detailPane.row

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
                                compact: true
                                variant: "ghost"
                                glyph: "arrow-left"
                                text: qsTr("Back")
                                accessibleName: qsTr("Back to list")
                                onClicked: tab.closeDetail()
                            }
                            Item { Layout.fillWidth: true }
                            TaosButton {
                                objectName: "decisionsOpenInApp"
                                visible: detailPane.row && detailPane.row.status === "pending"
                                variant: "primary"
                                glyph: "external-link"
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
                            C.ScrollBar.vertical: C.ScrollBar { policy: C.ScrollBar.AsNeeded }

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
