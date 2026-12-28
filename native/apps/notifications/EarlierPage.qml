// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0
import "qrc:/taos/qml/Taos/Apps/Logic.js" as Logic

// History: every notification the controller keeps, cleared or not, newest first.
// It asks only when it is opened (and then for each search and "Show more").
Item {
    id: page
    objectName: "historyPage"
    required property var store
    required property bool phone

    property bool loaded: false       // a first answer has arrived
    property bool failed: false       // the question itself could not be answered
    property bool busy: false
    property bool moreFailed: false
    property string nextBefore: ""    // the controller's cursor, sent back unchanged
    property string askedText: ""     // what the rows on screen answer
    property int asked: 0             // only the latest question is listened to

    signal back(bool byKeys)

    function opened(byKeys) {
        ask(false)
        backButton.forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.PopupFocusReason)
    }
    function forget() {
        asked++
        entries.clear()
        search.text = ""
        typing.stop()
        loaded = false; failed = false; busy = false; moreFailed = false
        nextBefore = ""; askedText = ""
    }
    function ask(more) {
        const mine = ++asked
        const query = { state: "all", limit: 50 }
        const text = more ? askedText : search.text   // the next page of the rows on screen
        if (text !== "")
            query.q = text
        if (more)
            query.before = nextBefore
        else
            nextBefore = ""
        busy = true
        failed = false
        moreFailed = false
        Taos.http("GET", "/api/notifications/history", query, null, function (ok, value, err) {
            if (mine === page.asked)
                page.take(more, text, ok && value ? value : null)
        })
    }
    function take(more, text, answer) {
        busy = false
        if (!answer || !answer.items) {
            if (more) {
                moreFailed = true
            } else {
                entries.clear()
                failed = true
                loaded = false   // nothing is known: the next try says "Loading..."
            }
            return
        }
        // "Show more" may be about to go: its focus must land somewhere
        const button = list.footerItem ? list.footerItem.button : null
        const held = more && button !== null && button.activeFocus
        const byKeys = held && button.visualFocus
        const first = entries.count
        if (!more)
            entries.clear()
        for (let i = 0; i < answer.items.length; i++) {
            const n = answer.items[i]
            entries.append({
                nid: n.id, ts: n.timestamp, level: n.level || "", title: n.title || "", message: n.message || "",
                source: n.source || "", dataJson: JSON.stringify(n.data || {}),
                day: Qt.formatDate(new Date(Logic.toMillis(n.timestamp)), "yyyy-MM-dd")
            })
        }
        nextBefore = answer.next_before || ""
        askedText = text
        loaded = true
        if (!more) {
            list.currentIndex = 0
            list.positionViewAtBeginning()
        } else if (held && nextBefore === "") {
            list.walkTo(Math.min(first, entries.count - 1), byKeys)
        }
    }
    // "Today", "Yesterday", "3 December", and the year when it is not this one
    function dayName(day) {
        Format.tick
        const now = new Date()
        const d = new Date(Number(day.slice(0, 4)), Number(day.slice(5, 7)) - 1, Number(day.slice(8, 10)))
        const form = Logic.clockTime(d.getTime() + 43200000, now.getTime()).form
        if (d.toDateString() === now.toDateString())
            return qsTr("Today")
        if (form === "yesterday")
            return qsTr("Yesterday")
        const words = d.getDate() + " " + Qt.locale("en_GB").monthName(d.getMonth())
        return d.getFullYear() === now.getFullYear() ? words : words + " " + d.getFullYear()
    }
    function leave() {
        if (search.text === "") {
            back(true)
            return
        }
        search.text = ""
        typing.stop()
        ask(false)
    }

    Shortcut {
        sequences: ["Escape"]
        enabled: page.visible
        onActivated: page.leave()
    }
    Timer { id: typing; interval: 300; onTriggered: page.ask(false) }
    ListModel { id: entries; objectName: "historyModel" }

    GridLayout {
        id: head
        x: (parent.width - width) / 2
        y: 8
        width: Math.min(parent.width - 24, 680)
        // too narrow for the title and the field beside each other: the field gets its own line
        readonly property bool stacked: page.phone || Look.isCompact(page.width)
        columns: stacked ? 2 : 3
        columnSpacing: 8
        rowSpacing: 8
        RoundButton {
            id: backButton
            objectName: "backButton"
            glyph: "chevron-left"
            accessibleName: qsTr("Back to Notifications")
            onClicked: page.back(visualFocus)
            KeyNavigation.backtab: page.nextBefore !== "" && list.footerItem ? list.footerItem.button : list.lastStop
        }
        TaosText {
            objectName: "historyTitle"
            Layout.fillWidth: true
            text: qsTr("History")
            font.pixelSize: page.phone ? Look.phoneTitle : 26
            font.weight: Font.Bold
            fontSizeMode: Text.HorizontalFit
            minimumPixelSize: Look.heading
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        TaosField {
            id: search
            objectName: "earlierSearch"
            Layout.columnSpan: head.stacked ? 2 : 1
            Layout.fillWidth: head.stacked
            Layout.preferredWidth: 220
            Layout.preferredHeight: page.phone ? Look.minHit : 36
            placeholderText: qsTr("Search")
            onTextEdited: typing.restart()
            // the list's one stop (the footer and the rows are siblings, in no useful order)
            KeyNavigation.tab: list.rowStop || backButton
        }
    }

    ListView {
        id: list
        objectName: "historyList"
        anchors { top: head.bottom; topMargin: 14; left: parent.left; right: parent.right; bottom: parent.bottom }
        visible: count > 0
        clip: true
        model: entries
        spacing: 8
        boundsBehavior: Flickable.StopAtBounds
        keyNavigationEnabled: false
        Accessible.role: Accessible.List
        Accessible.name: qsTr("History")
        C.ScrollBar.vertical: C.ScrollBar {
            interactive: page.phone ? false : undefined
            policy: C.ScrollBar.AsNeeded
            contentItem: Rectangle {
                implicitWidth: 6; radius: 3; color: Look.scrollbar
                opacity: parent.active ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Look.base } }
            }
        }
        // one Tab stop for the list; the arrows walk it
        readonly property Item rowStop: count > 0 && currentItem ? currentItem.stop : null
        readonly property Item lastStop: rowStop || search
        function walkTo(index, byKeys) {
            if (index < 0 || index >= count)
                return
            currentIndex = index
            positionViewAtIndex(index, ListView.Contain)
            forceLayout()
            if (currentItem)
                currentItem.takeFocus(byKeys !== false)
        }

        section.property: "day"
        section.delegate: Item {
            required property string section
            width: list.width
            height: heading.implicitHeight + 14
            TaosText {
                id: heading
                objectName: "dayHeading"
                x: (parent.width - width) / 2 + 4
                y: 6
                width: Math.min(parent.width - 24, 680)
                text: page.dayName(parent.section)
                font.pixelSize: Look.bodyLarge
                font.weight: Font.DemiBold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
        }

        delegate: Item {
            id: entry
            required property int index
            required property double ts
            required property string level
            required property string title
            required property string message
            required property string source
            required property string dataJson
            readonly property var rowData: JSON.parse(dataJson)
            readonly property var target: page.store.targetOf(source, rowData)
            readonly property bool opens: target.valid === true
            readonly property string agentName: Logic.notificationAgent({ data: rowData })
            readonly property var tile: Logic.notificationTile(source, level)
            readonly property string timeText: Qt.formatTime(new Date(Logic.toMillis(ts)), "HH:mm")

            readonly property Item stop: row
            function takeFocus(byKeys) {
                row.byMouse = !byKeys
                row.forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.OtherFocusReason)
            }
            function open() {
                if (opens)
                    page.store.requestOpen(target.app, target.props)
            }

            width: list.width
            height: card.height

            // The software renderer paints an icon that is wholly clipped away as if it had no clip,
            // over the head. It is 22 px in the middle of the picture: the icon alone is not painted then.
            readonly property real iconTop: y + card.height / 2 - 11
            readonly property bool iconInView: iconTop + 22 > list.contentY && iconTop < list.contentY + list.height

            Rectangle {
                id: card
                x: (parent.width - width) / 2
                width: Math.min(parent.width - 24, 680)
                height: row.height + 28
                radius: 22
                color: entry.opens && press.containsMouse ? Qt.tint(Look.card, Look.hover) : Look.card

                Item {
                    id: row
                    objectName: "historyRow"
                    x: 16
                    y: 14
                    width: parent.width - 32
                    height: Math.max(44, words.implicitHeight)
                    property bool byMouse: false   // pressed: no keyboard ring
                    activeFocusOnTab: entry.index === list.currentIndex
                    Accessible.role: entry.opens ? Accessible.Button : Accessible.StaticText
                    Accessible.name: entry.title + ". " + entry.message + ". "
                        + Format.relativeTime(entry.ts, Format.tick) + ", " + entry.source
                    Accessible.description: entry.opens ? qsTr("Opens the related app") : ""
                    Accessible.onPressAction: entry.open()
                    onActiveFocusChanged: {
                        if (!activeFocus) {
                            byMouse = false
                            return
                        }
                        list.currentIndex = entry.index
                        if (!byMouse)
                            list.positionViewAtIndex(entry.index, ListView.Contain)
                    }
                    KeyNavigation.tab: page.nextBefore !== "" && list.footerItem ? list.footerItem.button : backButton
                    Keys.onReturnPressed: entry.open()
                    Keys.onEnterPressed: entry.open()
                    Keys.onSpacePressed: entry.open()
                    Keys.onDownPressed: list.walkTo(entry.index + 1)
                    Keys.onUpPressed: list.walkTo(entry.index - 1)
                    Keys.onPressed: (e) => {
                        if (e.key === Qt.Key_Home) list.walkTo(0)
                        else if (e.key === Qt.Key_End) list.walkTo(list.count - 1)
                        else return
                        byMouse = false
                        e.accepted = true
                    }

                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: -4
                        radius: 10
                        color: "transparent"
                        border.width: 2
                        border.color: Look.focusRing
                        visible: row.activeFocus && !row.byMouse
                    }
                    Item {
                        id: picture
                        width: 44
                        height: 44
                        anchors.verticalCenter: parent.verticalCenter
                        // the agent's disc stays while its glyph (inside the shared Avatar) is left out
                        Rectangle {
                            visible: entry.agentName !== ""
                            anchors.fill: parent
                            radius: 22
                            color: face.fill
                        }
                        Avatar {
                            id: face
                            visible: entry.agentName !== ""
                            opacity: entry.iconInView ? 1 : 0
                            size: 44
                            filled: true
                            key: entry.agentName
                            glyph: "bot"
                        }
                        Rectangle {
                            visible: entry.agentName === ""
                            anchors.fill: parent
                            radius: 12
                            color: Look.fillHue(entry.tile.hue)
                            Glyph {
                                anchors.centerIn: parent
                                opacity: entry.iconInView ? 1 : 0
                                name: entry.tile.glyph
                                size: 22
                                color: Look.avatarInk
                            }
                        }
                    }
                    Column {
                        id: words
                        anchors.left: picture.right
                        anchors.leftMargin: 14
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        RowLayout {
                            width: words.width
                            spacing: 8
                            TaosText {
                                Layout.fillWidth: true
                                text: entry.title
                                elide: Text.ElideRight
                                wrapMode: page.phone ? Text.WordWrap : Text.NoWrap
                                maximumLineCount: page.phone ? 2 : 1
                                font.pixelSize: Look.bodyLarge
                                font.weight: Font.DemiBold
                            }
                            TaosText {
                                text: entry.timeText
                                tabular: true
                                font.pixelSize: Look.small
                                font.weight: Font.Medium
                                color: Look.textTertiary
                            }
                        }
                        TaosText {
                            visible: entry.message !== ""
                            width: words.width
                            text: entry.message
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            color: Look.textSecondary
                        }
                    }
                }
                MouseArea {
                    id: press
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: entry.opens ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: {
                        row.byMouse = true
                        row.forceActiveFocus(Qt.MouseFocusReason)
                        entry.open()
                    }
                }
            }
        }

        footer: Item {
            readonly property Item button: more
            width: list.width
            height: page.nextBefore !== "" ? more.implicitHeight + 24 : 16
            PillButton {
                id: more
                objectName: "showMore"
                anchors.horizontalCenter: parent.horizontalCenter
                y: 12
                visible: page.nextBefore !== ""
                big: true
                text: page.moreFailed ? qsTr("Try again") : qsTr("Show more")
                KeyNavigation.backtab: list.lastStop
                KeyNavigation.tab: backButton
                onClicked: if (!page.busy) page.ask(true)
            }
        }
    }

    TaosText {
        objectName: "historyLoading"
        anchors.centerIn: list
        visible: page.busy && !page.loaded && entries.count === 0
        text: qsTr("Loading...")
        color: Look.textTertiary
    }
    TaosText {
        objectName: "historyEmpty"
        anchors.centerIn: list
        visible: page.loaded && !page.failed && entries.count === 0 && page.askedText === ""
        text: qsTr("No notifications yet")
        color: Look.textSecondary
    }
    TaosText {
        objectName: "historyNoMatch"
        anchors.centerIn: list
        visible: page.loaded && !page.failed && entries.count === 0 && page.askedText !== ""
        text: qsTr("Nothing found")
        color: Look.textSecondary
    }
    ColumnLayout {
        objectName: "historyError"
        anchors.centerIn: list
        spacing: 12
        visible: page.failed
        EmptyState { glyph: "alert"; tone: "error"; title: qsTr("Can't load the history")
                     detail: qsTr("Check that your home server is on and connected, then try again.")
                     Layout.alignment: Qt.AlignHCenter }
        TaosButton { objectName: "historyRetry"; Layout.alignment: Qt.AlignHCenter; text: qsTr("Try again"); glyph: "history"
                     onClicked: {   // it goes away while asking
                         backButton.forceActiveFocus(visualFocus ? Qt.TabFocusReason : Qt.PopupFocusReason)
                         page.ask(false)
                     } }
    }
}
