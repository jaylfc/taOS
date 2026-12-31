// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0

SideList {
    id: root
    title: qsTr("Decisions")
    actionGlyph: "clock"
    actionName: qsTr("Earlier decisions")
    searchName: qsTr("Search decisions")

    property var waitingRows: []
    property var answeredRows: []
    property var withdrawnRows: []
    property bool answeredHasMore: false
    property string selectedKey: ""
    property string searchQuery: root.query
    readonly property int waitingCount: waitingRows.length
    readonly property string answeredCountText: answeredHasMore ? (String(answeredRows.length) + "+") : String(answeredRows.length)
    readonly property bool hasSearch: root.query.trim() !== ""
    readonly property bool nothingFound: hasSearch && visibleWaiting.length === 0 && visibleAnswered.length === 0

    signal rowChosen(string key)
    signal earlierRequested()
    signal rowMoved(string key)

    function matches(row) {
        if (!root.hasSearch) return true
        const q = root.query.toLowerCase()
        const name = String(row.name || "").toLowerCase()
        const status = String(row.status || "").toLowerCase()
        return name.indexOf(q) >= 0 || status.indexOf(q) >= 0
    }

    readonly property var visibleWaiting: {
        const out = []
        for (let i = 0; i < waitingRows.length; i++)
            if (matches(waitingRows[i])) out.push(waitingRows[i])
        return out
    }
    readonly property var visibleAnswered: {
        const out = []
        if (!root.hasSearch) {
            const n = Math.min(5, answeredRows.length)
            for (let i = 0; i < n; i++) out.push(answeredRows[i])
            return out
        }
        for (let i = 0; i < answeredRows.length; i++)
            if (matches(answeredRows[i])) out.push(answeredRows[i])
        for (let j = 0; j < withdrawnRows.length; j++)
            if (matches(withdrawnRows[j])) out.push(withdrawnRows[j])
        return out
    }

    function firstVisibleKey() {
        if (visibleWaiting.length > 0) return visibleWaiting[0].key
        if (visibleAnswered.length > 0) return visibleAnswered[0].key
        return ""
    }

    function lastVisibleKey() {
        if (visibleAnswered.length > 0) return visibleAnswered[visibleAnswered.length - 1].key
        if (visibleWaiting.length > 0) return visibleWaiting[visibleWaiting.length - 1].key
        return ""
    }

    function keyAfter(key, delta) {
        const all = []
        for (let i = 0; i < visibleWaiting.length; i++) all.push(visibleWaiting[i].key)
        for (let j = 0; j < visibleAnswered.length; j++) all.push(visibleAnswered[j].key)
        if (all.length === 0) return ""
        let at = all.indexOf(key)
        if (at < 0) at = delta > 0 ? -1 : all.length
        const next = Math.max(0, Math.min(all.length - 1, at + delta))
        return all[next]
    }

    function rowForKey(key) {
        for (let i = 0; i < waitingRows.length; i++)
            if (waitingRows[i].key === key) return waitingRows[i]
        for (let j = 0; j < answeredRows.length; j++)
            if (answeredRows[j].key === key) return answeredRows[j]
        return null
    }

    function scrollToKey(key) {
        for (let i = 0; i < waitingRepeater.count; i++) {
            const it = waitingRepeater.itemAt(i)
            if (it && it.rowKey === key) { flick.ensureVisible(it); return }
        }
        for (let j = 0; j < answeredRepeater.count; j++) {
            const it = answeredRepeater.itemAt(j)
            if (it && it.rowKey === key) { flick.ensureVisible(it); return }
        }
    }

    function rowItems() {
        const all = []
        for (let i = 0; i < waitingRepeater.count; i++) {
            const it = waitingRepeater.itemAt(i)
            if (it && it.visible) all.push(it)
        }
        for (let j = 0; j < answeredRepeater.count; j++) {
            const it = answeredRepeater.itemAt(j)
            if (it && it.visible) all.push(it)
        }
        return all
    }

    // Up and Down move between rows. From the search box (no row has focus) Down lands on the first row.
    // On a wide window the row is chosen and the focus stays in the list.
    function moveRow(delta) {
        const all = rowItems()
        if (all.length === 0) return
        let at = -1
        for (let i = 0; i < all.length; i++) {
            if (all[i].activeFocus) { at = i; break }
        }
        const next = at < 0 ? (delta > 0 ? all[0] : all[all.length - 1])
                            : all[Math.max(0, Math.min(all.length - 1, at + delta))]
        if (!Look.isCompact(Window.width)) root.rowMoved(next.rowKey)
        scrollToKey(next.rowKey)
        next.forceActiveFocus(Qt.TabFocusReason)
    }

    Keys.onUpPressed: root.moveRow(-1)
    Keys.onDownPressed: root.moveRow(1)

    onAction: root.earlierRequested()

    Flickable {
        id: flick
        objectName: "sideFlick"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: width
        contentHeight: sideCol.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        C.ScrollBar.vertical: C.ScrollBar {
            interactive: Look.phoneRoom(Window.width) ? false : undefined
            policy: C.ScrollBar.AsNeeded
            contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar; opacity: parent.active ? 1 : 0 }
        }

        function ensureVisible(item) {
            const top = item.mapToItem(sideCol, 0, 0).y
            const bottom = top + item.height
            if (top < contentY) contentY = top
            else if (bottom > contentY + height) contentY = bottom - height
        }

        Column {
            id: sideCol
            width: flick.width
            spacing: 2
            Keys.onUpPressed: root.moveRow(-1)
            Keys.onDownPressed: root.moveRow(1)

            GroupHeader {
                id: pendingBadge
                objectName: "pendingBadge"
                width: sideCol.width
                visible: root.visibleWaiting.length > 0
                title: qsTr("Waiting for you")
                groupColor: Look.hue("blue")
                count: root.waitingCount
            }

            Repeater {
                id: waitingRepeater
                model: root.visibleWaiting
                delegate: PersonRow {
                    required property var modelData
                    required property int index
                    readonly property string rowKey: modelData.key || ""
                    width: sideCol.width
                    visible: pendingBadge.open
                    objectName: "row_" + rowKey
                    name: modelData.name || ""
                    status: modelData.status || ""
                    time: modelData.time || ""
                    glyph: modelData.glyph || "bot"
                    person: modelData.person === true
                    personKey: modelData.personKey || ""
                    attention: modelData.attention === true
                    selected: root.selectedKey === rowKey
                    onClicked: root.rowChosen(rowKey)
                }
            }

            GroupHeader {
                id: answeredHeader
                objectName: "answeredHeader"
                width: sideCol.width
                visible: root.visibleAnswered.length > 0
                title: qsTr("Answered")
                groupColor: Look.textSecondary
                count: root.hasSearch ? root.visibleAnswered.length : root.answeredRows.length
                countText: root.hasSearch ? "" : (root.answeredHasMore ? root.answeredCountText : "")
            }

            Repeater {
                id: answeredRepeater
                model: root.visibleAnswered
                delegate: PersonRow {
                    required property var modelData
                    required property int index
                    readonly property string rowKey: modelData.key || ""
                    width: sideCol.width
                    visible: answeredHeader.open
                    objectName: "row_" + rowKey
                    name: modelData.name || ""
                    status: modelData.status || ""
                    time: modelData.time || ""
                    glyph: modelData.glyph || "bot"
                    person: modelData.person === true
                    personKey: modelData.personKey || ""
                    selected: root.selectedKey === rowKey
                    onClicked: root.rowChosen(rowKey)
                }
            }

            C.AbstractButton {
                id: showAllBtn
                objectName: "showAllAnswered"
                width: sideCol.width
                visible: !root.hasSearch && answeredHeader.open && root.answeredRows.length > 5
                implicitHeight: visible ? (Look.phoneRoom(Window.width) ? Look.minHit : 34) : 0
                focusPolicy: Qt.StrongFocus
                hoverEnabled: true
                text: qsTr("Show all (%1)").arg(root.answeredCountText)
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Show all %1 answered decisions").arg(root.answeredCountText)
                onClicked: root.earlierRequested()
                background: Rectangle {
                    radius: Look.radiusRow
                    color: showAllBtn.hovered ? Look.hover : "transparent"
                    border.width: showAllBtn.visualFocus ? 2 : 0
                    border.color: Look.focusRing
                }
                contentItem: TaosText {
                    leftPadding: 12
                    rightPadding: 12
                    verticalAlignment: Text.AlignVCenter
                    text: showAllBtn.text
                    font.pixelSize: Look.small
                    font.weight: Font.Medium
                    color: Look.accent
                }
            }

            TaosText {
                objectName: "nothingFound"
                visible: root.nothingFound
                width: sideCol.width
                leftPadding: 10
                topPadding: 12
                text: qsTr("Nothing found")
                color: Look.textSecondary
                font.pixelSize: Look.body
            }
        }
    }
}
