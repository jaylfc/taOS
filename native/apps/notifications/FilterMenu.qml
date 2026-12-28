// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import "qrc:/taos/qml/Taos/Apps/Logic.js" as Logic

// "Show only some": the one menu for what the notification list shows. A popup under its button on a
// desktop, a sheet from the bottom on a phone (`sheet`), built like MoveMenu.qml. Up and Down move, Return
// or Space chooses, Escape closes; the focus goes back to the button. The focus is on the line itself, so a
// screen reader says where it is.
C.Popup {
    id: root
    objectName: "filterMenu"
    property var store                // the NotificationFeed
    property Item button              // what opened it
    property Item undo                // where the focus goes after a clear by keyboard
    property Item handOn: null
    property bool sheet: false        // a phone: from the bottom, with "Clear all" in it
    property bool byKeyboard: false
    property int current: 0
    property point spot: Qt.point(0, 0)

    parent: C.Overlay.overlay
    modal: true
    dim: sheet
    focus: true
    padding: 6
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    width: sheet ? (parent ? parent.width : 360) : 260
    height: Math.min(column.implicitHeight + topPadding + bottomPadding, parent ? parent.height - 16 : 600)
    x: sheet ? 0 : Math.max(8, spot.x - width)
    y: sheet ? (parent ? parent.height - height : 0) : Math.max(8, Math.min(spot.y, (parent ? parent.height : 600) - height - 8))
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.fast } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Look.fast } }

    // Every line there is: what to show, then the levels, then one line for each source name, then the actions.
    readonly property var lines: {
        const out = []
        if (!store)
            return out
        const level = store.levelFilter, source = store.sourceFilter, unread = store.unreadOnly
        const filtered = level !== "" || source !== "" || unread
        const add = (key, words, ticked, extra) =>
            out.push(Object.assign({ key: key, words: words, ticked: ticked, tickable: true, usable: true, rule: false }, extra || {}))
        add("everything", qsTr("Everything"), !filtered)
        add("new", qsTr("New only"), unread)
        add("info", qsTr("Information"), level === "info", { rule: true })
        add("success", qsTr("Good news"), level === "success")
        add("warning", qsTr("Warnings"), level === "warning")
        add("error", qsTr("Problems"), level === "error")
        const names = [], ids = {}
        for (const id of store.sources) {
            const name = Logic.sourceName(id)
            if (ids[name] === undefined) {
                ids[name] = []
                names.push(name)
            }
            ids[name].push(id)
        }
        const chosen = source === "" ? [] : source.split(",")
        names.forEach((name, i) => add("source-" + ids[name][0], name, ids[name].some(id => chosen.indexOf(id) >= 0),
                                       { ids: ids[name].join(","), rule: i === 0 }))
        if (sheet)
            add("clear", filtered ? qsTr("Clear these") : qsTr("Clear all"), false,
                { tickable: false, usable: store.clearableCount > 0, rule: true, name: "clearAll" })
        add("read", qsTr("Mark all as read"), false,
            { tickable: false, usable: store.unreadCount > 0, rule: !sheet, name: "markAllRead" })
        return out
    }

    function choose(line, byKeys) {
        if (!line || !line.usable)
            return
        const key = line.key
        if (key === "everything") {
            store.levelFilter = ""
            store.sourceFilter = ""
            store.unreadOnly = false
        } else if (key === "new") {
            store.unreadOnly = !store.unreadOnly
        } else if (key === "clear") {
            store.clearAll()
            if (byKeys)
                handOn = undo
        } else if (key === "read") {
            store.markAllRead()
        } else if (line.ids !== undefined) {
            store.sourceFilter = line.ticked ? "" : line.ids
        } else {
            store.levelFilter = store.levelFilter === key ? "" : key
        }
        close()
    }
    function focusLine(index) {
        const item = repeater.itemAt(index)
        if (!item)
            return
        current = index
        // the ring is for the keys: a menu opened by mouse or touch starts without one
        item.forceActiveFocus(byKeyboard ? Qt.TabFocusReason : Qt.PopupFocusReason)
        if (item.y < flick.contentY)
            flick.contentY = item.y
        else if (item.y + item.height > flick.contentY + flick.height)
            flick.contentY = item.y + item.height - flick.height
    }
    function step(delta) {
        byKeyboard = true
        for (let i = current + delta; i >= 0 && i < lines.length; i += delta)
            if (lines[i].usable) {
                focusLine(i)
                return
            }
    }
    function place() {
        if (button && parent)
            spot = button.mapToItem(parent, button.width, button.height + 6)
    }

    onAboutToShow: { flick.contentY = 0; place() }
    onOpened: focusLine(0)
    onClosed: {
        const to = handOn && handOn.visible ? handOn : button
        if (to)
            to.forceActiveFocus(handOn || byKeyboard ? Qt.TabFocusReason : Qt.PopupFocusReason)
        handOn = null
    }
    // A filter on "Apps" means every source of that name, also one that turns up while it is on.
    Connections {
        target: root.store
        function onCountsChanged() {
            const chosen = root.store.sourceFilter.split(",").filter(id => id !== "")
            if (chosen.length === 0)
                return
            const names = chosen.map(id => Logic.sourceName(id))
            const late = root.store.sources.filter(id => chosen.indexOf(id) < 0 && names.indexOf(Logic.sourceName(id)) >= 0)
            if (late.length > 0)
                root.store.sourceFilter = chosen.concat(late).join(",")
        }
    }
    Connections {
        target: root.parent
        function onWidthChanged() { Qt.callLater(root.place) }
    }

    C.Overlay.modal: Rectangle { color: root.sheet ? Look.scrim : "transparent" }
    background: Rectangle {
        radius: root.sheet ? Look.radiusRow : Look.radiusCard
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
    }

    contentItem: Flickable {
        id: flick
        objectName: "filterList"
        clip: true
        contentWidth: width
        contentHeight: column.implicitHeight
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        Accessible.role: Accessible.PopupMenu
        Accessible.name: qsTr("Show only some")
        Column {
            id: column
            width: flick.width
            Repeater {
                id: repeater
                // a number, so that a line keeps the focus while the list behind it changes
                model: root.lines.length
                delegate: C.ItemDelegate {
                    id: row
                    required property int index
                    readonly property var line: root.lines[index] || ({})
                    readonly property string words: line.words || ""
                    readonly property bool ticked: line.ticked === true
                    objectName: line.name || "filterLine-" + (line.key || "")
                    width: column.width
                    topInset: line.rule ? 9 : 0
                    topPadding: topInset
                    bottomPadding: 0
                    leftPadding: 10
                    rightPadding: 10
                    implicitHeight: (root.sheet ? Look.minHit + 8 : 38) + topInset
                    enabled: line.usable === true
                    hoverEnabled: true
                    Accessible.role: Accessible.MenuItem
                    Accessible.name: words
                    Accessible.checkable: line.tickable === true
                    Accessible.checked: ticked
                    Accessible.onPressAction: root.choose(line, false)
                    onClicked: root.choose(line, false)
                    Keys.onPressed: (e) => {
                        e.accepted = true
                        if (e.key === Qt.Key_Up) {
                            root.step(-1)
                        } else if (e.key === Qt.Key_Down) {
                            root.step(1)
                        } else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter || e.key === Qt.Key_Space) {
                            root.byKeyboard = true
                            root.choose(row.line, true)
                        } else if (e.key === Qt.Key_Escape) {
                            root.byKeyboard = true
                            root.close()
                        } else {
                            e.accepted = false
                        }
                    }
                    background: Rectangle {
                        radius: Look.radiusControl
                        color: row.down ? Look.pressed : row.hovered || row.visualFocus ? Look.hover : "transparent"
                        border.width: row.visualFocus ? 2 : 0
                        border.color: Look.focusRing
                        Rectangle {
                            visible: row.line.rule === true
                            y: -5
                            width: parent.width
                            height: 1
                            color: Look.hairline
                        }
                    }
                    contentItem: RowLayout {
                        spacing: 10
                        Glyph {
                            name: "check"
                            size: 16
                            stroke: 2.6
                            color: Look.text
                            opacity: row.ticked ? 1 : 0
                        }
                        TaosText {
                            Layout.fillWidth: true
                            text: row.words
                            elide: Text.ElideRight
                            font.pixelSize: root.sheet ? Look.bodyLarge : Look.bodyMedium
                            color: row.enabled ? Look.text : Look.textTertiary
                        }
                    }
                }
            }
        }
    }
}
