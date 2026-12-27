// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// The Timeline tab: cards over time, the past only. A time axis at the top shows the chosen range
// (days for a week, weeks for a month, months for a quarter, hours for today) and a line for now.
// Each card is a bar from its claim to its close (open work runs to now), placed by time over the full
// width and clipped to the range, with a mark at created_at. Cards nobody holds are listed last under
// "Nobody". The arrows move the range in time (previous / next week, never past today); "Today"
// returns to now. Nothing is selected until the person chooses a row.
Item {
    id: root
    objectName: "timelineTab"
    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine: to open a card on the board
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: the engine does no work then
    required property var startupArgs

    TimelineEngine {
        id: engine
        objectName: "timelineEngine"
        projectId: context.projectId
        narrow: root.narrow
        active: root.active
    }

    // ---- one column: title, buttons, range, axis, list ---------------------------------------------
    ColumnLayout {
        id: header
        anchors.fill: parent
        anchors.margins: root.mid ? Look.space5 : Look.space4
        spacing: Look.space4

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3

            TaosText {
                text: qsTr("Timeline")
                font.pixelSize: Look.pageTitle
                font.weight: Font.DemiBold
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("Timeline")
            }
            Item { Layout.fillWidth: true }

            TaosButton {
                objectName: "rangePrev"
                glyph: "chevron-left"
                accessibleName: qsTr("Previous range")
                onClicked: engine.moveRange(-1)
            }
            TaosButton {
                objectName: "rangeToday"
                text: qsTr("Today")
                variant: engine.range === "today" ? "primary" : "default"
                accessibleName: qsTr("Today")
                onClicked: engine.setRange("today")
            }
            TaosButton {
                objectName: "rangeNext"
                glyph: "chevron-right"
                accessibleName: qsTr("Next range")
                onClicked: engine.moveRange(1)
            }
            TaosButton {
                objectName: "rangeWeek"
                visible: !root.narrow
                text: qsTr("This week")
                variant: engine.range === "week" ? "primary" : "default"
                accessibleName: qsTr("This week")
                onClicked: engine.setRange("week")
            }
            TaosButton {
                objectName: "rangeMonth"
                visible: !root.narrow
                text: qsTr("This month")
                variant: engine.range === "month" ? "primary" : "default"
                accessibleName: qsTr("This month")
                onClicked: engine.setRange("month")
            }
            TaosButton {
                objectName: "rangeQuarter"
                visible: !root.narrow
                text: qsTr("This quarter")
                variant: engine.range === "quarter" ? "primary" : "default"
                accessibleName: qsTr("This quarter")
                onClicked: engine.setRange("quarter")
            }
        }

        TaosText {
            objectName: "rangeTitle"
            text: engine.rangeTitle
            font.pixelSize: Look.bodyMedium
            font.weight: Font.DemiBold
            color: Look.textSecondary
            Layout.fillWidth: true
            Accessible.role: Accessible.StaticText
            Accessible.name: engine.rangeTitle
        }

        TaosText {
            objectName: "rangeNote"
            text: engine.cappedText
            color: Look.warning
            font.pixelSize: Look.small
            visible: engine.capped
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }

        TaosText {
            objectName: "refreshFailedNote"
            text: qsTr("Could not refresh. Showing the cards loaded before.")
            color: Look.warning
            font.pixelSize: Look.small
            visible: engine.refreshFailed
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }

        // on a phone the range buttons get their own line, so every range can be chosen
        RowLayout {
            Layout.fillWidth: true
            visible: root.narrow
            spacing: Look.space2
            Repeater {
                model: ["week", "month", "quarter"]
                TaosButton {
                    required property string modelData
                    objectName: "phoneRange-" + modelData
                    text: modelData === "week" ? qsTr("This week") : (modelData === "month" ? qsTr("This month") : qsTr("This quarter"))
                    variant: engine.range === modelData ? "primary" : "default"
                    Layout.fillWidth: true
                    Layout.minimumHeight: Look.minHit
                    onClicked: engine.setRange(modelData)
                }
            }
        }

        // ---- the time axis: ticks for the range and a line for now ---------------------------------
        Item {
            id: axis
            objectName: "timelineAxis"
            Layout.fillWidth: true
            height: Look.space6 * 1.5
            property real start: engine.rangeStart
            property real end: engine.rangeEnd
            property real now: engine.now
            readonly property real span: Math.max(end - start, 1)

            // days for a week, weeks for a month, months for a quarter, hours for today, on local boundaries
            function tickLabel(d, kind) {
                if (kind === "hours")
                    return Qt.formatTime(d, "HH:mm")
                if (kind === "months")
                    return Qt.formatDate(d, "MMM")
                return Qt.formatDate(d, "d MMM")
            }
            function ticks() {
                const s = start, e = end, span = Math.max(e - s, 1);
                const kind = engine.range === "today" ? "hours" : (engine.range === "week" ? "days" : (engine.range === "month" ? "weeks" : "months"));
                const out = [];
                if (!(e > s))
                    return out;
                let d = new Date(s * 1000);
                if (kind === "hours") {
                    d.setMinutes(0, 0, 0);
                    if (d.getTime() / 1000 < s) d.setHours(d.getHours() + 1);
                } else {
                    d.setHours(0, 0, 0, 0);
                    if (d.getTime() / 1000 < s) d.setDate(d.getDate() + 1);
                    if (kind === "months") {
                        d.setDate(1);
                        if (d.getTime() / 1000 < s) d.setMonth(d.getMonth() + 1);
                    }
                }
                // on a narrow axis show fewer labels so they do not overlap
                const room = Math.max(1, Math.floor(width / 64));
                let guard = 0;
                const all = [];
                while (d.getTime() / 1000 <= e && guard++ < 400) {
                    all.push(new Date(d.getTime()));
                    if (kind === "hours") d.setHours(d.getHours() + 1);
                    else if (kind === "days") d.setDate(d.getDate() + 1);
                    else if (kind === "weeks") d.setDate(d.getDate() + 7);
                    else d.setMonth(d.getMonth() + 1);
                }
                const every = Math.max(1, Math.ceil(all.length / room));
                for (let i = 0; i < all.length; i += every) {
                    const t = all[i].getTime() / 1000;
                    out.push({ x: (t - s) / span * width, label: tickLabel(all[i], kind) });
                }
                return out;
            }
            function at(when) { return Math.max(0, Math.min(width, (when - start) / span * width)); }

            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: parent.width
                height: 1
                color: Look.hairline
                anchors.verticalCenter: parent.verticalCenter
            }
            Repeater {
                model: axis.ticks()
                delegate: Item {
                    id: tickItem
                    x: Math.max(0, Math.min(axis.width - width, modelData.x - width / 2))
                    width: 56
                    height: parent.height
                    readonly property bool atLeft: x <= 0
                    readonly property bool atRight: x + width >= axis.width
                    Rectangle {
                        id: tickMark
                        objectName: "timelineTick"
                        // the tick sits at its own moment, also when the label box is pushed in at an edge
                        x: Math.max(-tickItem.x, Math.min(axis.width - tickItem.x - width, modelData.x - tickItem.x - width / 2))
                        width: 1
                        height: 6
                        color: Look.textTertiary
                        anchors.top: parent.top
                    }
                    TaosText {
                        anchors.top: parent.top
                        anchors.topMargin: 8
                        // centred over the tick; at the edges of the axis kept inside and aligned to that edge
                        x: tickItem.atLeft ? 0 : (tickItem.atRight ? parent.width - width : tickMark.x + tickMark.width / 2 - width / 2)
                        horizontalAlignment: tickItem.atLeft ? Text.AlignLeft : (tickItem.atRight ? Text.AlignRight : Text.AlignHCenter)
                        text: modelData.label
                        font.pixelSize: Look.caption
                        color: Look.textTertiary
                        width: parent.width
                        wrapMode: Text.NoWrap
                    }
                }
            }
            Rectangle {
                objectName: "timelineNow"
                visible: axis.now >= axis.start && axis.now <= axis.end   // a past range has no now
                x: axis.at(axis.now)
                width: 2
                height: parent.height
                color: Look.accent
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        // ---- the rows: grouped by person, Nobody last; the list fills the remaining height ----------
        Item {
            id: listArea
            objectName: "timelineList"
            Layout.fillHeight: true
            Layout.fillWidth: true

            // loading: shown at once, not hidden inside a loader
            ColumnLayout {
                id: loading
                anchors.centerIn: parent
                width: Math.min(parent.width, Look.space6 * 10)
                visible: engine.state === "loading"
                spacing: Look.space3
                Skeleton {
                    objectName: "timelineSkeleton"
                    Layout.fillWidth: true
                    height: Look.space6 * 2
                    radius: Look.radiusCard
                }
                Skeleton {
                    Layout.preferredWidth: Math.min(parent.width, Look.space4 * 15)
                    height: Look.space6
                    radius: Look.radiusCard
                }
            }

            // the empty range: a clear action, and it says the range is empty
            EmptyState {
                anchors.centerIn: parent
                visible: engine.state === "ready" && engine.rows.length === 0
                glyph: "clock"
                title: qsTr("No cards in this range")
                detail: qsTr("This range has no cards. Try a wider range, or move the range with the arrow keys.")
                tone: "neutral"
            }

            // the list view - always present
            ListView {
                id: list
                objectName: "timelineRows"
                anchors.fill: parent
                model: engine.rows
                keyNavigationEnabled: false   // the page moves the choice, over closed groups too
                clip: true
                C.ScrollBar.vertical: C.ScrollBar { policy: root.narrow ? C.ScrollBar.AlwaysOff : C.ScrollBar.AsNeeded }

                section.property: "personKey"
                section.criteria: ViewSection.FullString
                section.delegate: Item {
                    id: sectionRoot
                    required property string section
                    readonly property var group: root.groupOf(sectionRoot.section)
                    implicitHeight: root.narrow ? Look.minHit : 36
                    width: ListView.view ? ListView.view.width : 0
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Look.space1
                        anchors.rightMargin: Look.space2
                        spacing: Look.space2
                        Avatar {
                            visible: sectionRoot.section !== "nobody"
                            name: sectionRoot.group.groupName
                            key: sectionRoot.group.assignee_id
                            size: 28
                            filled: true
                            person: false
                        }
                        GroupHeader {
                            objectName: "groupHeader-" + sectionRoot.section
                            title: sectionRoot.group.groupName
                            count: sectionRoot.group.groupCount
                            groupColor: Look.hue(sectionRoot.group.groupName)
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            open: !root.isFolded(sectionRoot.section)
                            // the press sets `open` itself: bind it again, the list uses this head for other groups too
                            onClicked: {
                                root.toggleGroup(sectionRoot.section)
                                open = Qt.binding(() => !root.isFolded(sectionRoot.section))
                            }
                        }
                    }
                }

                delegate: Item {
                    id: slot
                    required property var modelData
                    readonly property bool folded: root.isFolded(modelData.personKey)
                    width: list.width
                    height: folded ? 0 : line.implicitHeight + Look.space2
                    visible: !folded
                    TimelineRow {
                        id: line
                        row: slot.modelData
                        narrow: root.narrow
                        now: engine.now
                        rangeStart: engine.rangeStart
                        rangeEnd: engine.rangeEnd
                        selected: engine.selectedId === slot.modelData.id
                        width: slot.width
                        height: implicitHeight
                        onActivated: (id) => root.openRow(id)
                    }
                }
            }
        }
    }

    // ---- a page that said no, or cannot be reached --------------------------------------------------
    Item {
        anchors.fill: parent
        visible: engine.state === "refused" || engine.state === "error"
        ColumnLayout {
            anchors.centerIn: parent
            spacing: Look.space3
            EmptyState {
                glyph: engine.state === "refused" ? "lock" : "wifi-off"
                title: engine.state === "refused" ? qsTr("This project is not yours to read")
                                                  : qsTr("The timeline is not available")
                detail: engine.errorText
                tone: engine.state === "refused" ? "warning" : "danger"
            }
            TaosButton {
                objectName: "timelineRetry"
                text: qsTr("Try again")
                onClicked: engine.refresh()
            }
        }
    }

    // ---- the phone: the card, as a page with a Back -------------------------------------------------
    Rectangle {
        id: detailPage
        objectName: "detailPage"
        anchors.fill: parent
        visible: root.narrow && root.detailOpen && engine.selectedId !== ""
        color: Look.ground
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 16
            spacing: Look.space3
            RowLayout {
                Layout.fillWidth: true
                TaosButton {
                    objectName: "timelineBack"
                    text: qsTr("Back")
                    onClicked: {
                        engine.clearSelection()
                        root.detailOpen = false
                    }
                }
                Item { Layout.fillWidth: true }
            }
            TaosText {
                text: (engine.selected && engine.selected.title) ? String(engine.selected.title) : ""
                font.pixelSize: Look.heading
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
                Layout.fillWidth: true
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            TaosText {
                text: engine.selected
                      ? (String(engine.selected.who || "") + ", " + String(engine.selected.what || ""))
                      : ""
                color: Look.textSecondary
                font.pixelSize: Look.body
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            TaosButton {
                objectName: "timelineOpenCard"
                text: qsTr("Open on the board")
                Layout.fillWidth: true
                onClicked: {
                    root.board.selectCard(engine.selected.id)
                    engine.clearSelection()
                    root.detailOpen = false
                }
            }
        }
    }

    focus: true

    // the group head of a section: the first row of that person
    function groupOf(key) {
        const rows = engine.rows
        for (let i = 0; i < rows.length; ++i)
            if (rows[i].personKey === key)
                return rows[i]
        return { personKey: key, groupName: "", groupCount: 0, assignee_id: "" }
    }

    // the phone's card page is open: only a press on a card or Enter opens it
    property bool detailOpen: false
    // the people whose group is closed
    property var foldedGroups: []
    function isFolded(key) { return foldedGroups.indexOf(key) >= 0 }
    function toggleGroup(key) {
        foldedGroups = isFolded(key) ? foldedGroups.filter(k => k !== key) : foldedGroups.concat([key])
    }

    function openRow(id) {
        engine.select(id)
        if (root.narrow)
            root.detailOpen = true
        else
            root.board.selectCard(id)
    }
    // the next card up or down that is not in a closed group, kept in view
    function moveRow(step) {
        const rows = engine.rows
        const at = rows.findIndex(r => r.id === engine.selectedId)
        let i = at < 0 ? (step > 0 ? 0 : rows.length - 1) : at + step
        while (i >= 0 && i < rows.length && isFolded(rows[i].personKey))
            i += step
        if (i < 0 || i >= rows.length)
            return
        engine.select(rows[i].id)
        list.positionViewAtIndex(i, ListView.Contain)
    }

    Keys.onPressed: (e) => {
        if (!root.active)
            return
        if (e.key === Qt.Key_Left || e.key === Qt.Key_Right) {
            engine.moveRange(e.key === Qt.Key_Left ? -1 : 1)
            e.accepted = true
        } else if (e.key === Qt.Key_Down || e.key === Qt.Key_Up) {
            moveRow(e.key === Qt.Key_Down ? 1 : -1)
            e.accepted = true
        } else if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && engine.selectedId !== "") {
            openRow(engine.selectedId)
            e.accepted = true
        } else if (e.key === Qt.Key_Escape && engine.selectedId !== "") {
            // with nothing chosen Escape is left alone
            engine.clearSelection()
            root.detailOpen = false
            e.accepted = true
        }
    }
}
