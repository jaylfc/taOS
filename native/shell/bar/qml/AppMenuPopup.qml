// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The window of an open menu of the bar: the focused app's menus (kind "app") or the menu of a status icon
// (kind "status"). A clear layer over the whole output: a click beside the menu closes it, and moving along
// the bar's titles opens the neighbour. Left and Right change menus, Up and Down rows, Escape goes back.
FocusScope {
    id: root
    objectName: "appMenuPopup"
    property int barHeight: 40
    property string barEdge: "top"
    property real anchorRight: width - 8
    readonly property bool atBottom: barEdge === "bottom"
    readonly property bool isApp: MenuHost.menuKind === "app"
    // Where the titles stand in the bar: [{index, x, width}], in the order drawn.
    readonly property var titles: MenuHost.titleRects
    property int current: MenuHost.menuIndex
    property var path: []             // the open submenu rows, outermost first
    property int serial: 0            // the window these rows were drawn for
    property var menuRows: []
    property string typed: ""

    focus: true

    function rowsFor(index) {
        if (!isApp) return StatusIcons.rows(MenuHost.statusId)
        if (index !== -2) return AppMenu.rows(index)
        // The folded titles, each a submenu.
        const out = []
        for (let i = MenuHost.foldedFrom; i < AppMenu.titles.length; ++i)
            out.push({ id: "fold:" + i, text: AppMenu.titles[i], enabled: true, submenu: true, rows: AppMenu.rows(i) })
        return out
    }
    function rowsAt(level) {
        let rows = menuRows
        for (let i = 0; i < level; ++i)
            rows = rows[path[i]] && rows[path[i]].rows ? rows[path[i]].rows : []
        return rows
    }
    function refresh() {
        menuRows = rowsFor(current)
        setLevels(1)
        path = []
        Qt.callLater(focusFirst)
    }
    function focusFirst() {
        const list = listAt(0)
        if (list) list.focusRow(list.step(-1, 1))
    }
    // One panel per open level. Added and removed one by one: a new model would rebuild them all, and the row
    // with the keyboard with them.
    function setLevels(n) {
        while (depth.count < n) depth.append({})
        if (depth.count > n) depth.remove(n, depth.count - n)
    }
    function listAt(level) { const l = levels.itemAt(level); return l ? l.item : null }
    function open(index) {
        if (index === current) return
        current = index
        if (isApp) AppMenu.aboutToShow(index)
        refresh()
    }
    function neighbour(delta) {
        const all = titles
        if (!isApp || all.length < 2) return
        for (let i = 0; i < all.length; ++i)
            if (all[i].index === current) { open(all[(i + delta + all.length) % all.length].index); return }
    }
    function openSub(level, row) {
        const rows = rowsAt(level)
        const r = rows[row]
        const next = path.slice(0, level)
        if (r && r.submenu && r.enabled !== false) next.push(row)
        path = next
        setLevels(next.length + 1)
    }
    function close(giveBack) {
        if (giveBack && isApp) AppMenu.giveBackFocus()
        MenuHost.finishClose()
    }
    function choose(level, row) {
        const r = rowsAt(level)[row]
        if (!r || r.enabled === false) return
        if (r.submenu) {
            openSub(level, row)
            Qt.callLater(() => { const l = listAt(level + 1); if (l) l.focusRow(l.step(-1, 1)) })
            return
        }
        // The press goes out after the overlay has given the keyboard back to the window.
        if (isApp) AppMenu.choose(serial, r.id)
        else StatusIcons.press(MenuHost.statusId, r.id)
        MenuHost.finishClose()
    }
    function deepest() { return depth.count - 1 }

    Keys.onPressed: (event) => {
        let level = deepest()
        let list = listAt(level)
        if (!list) return
        let at = list.cursor()
        if (at < 0 && level > 0) { level -= 1; list = listAt(level); at = list.cursor() }
        event.accepted = true
        if (event.key === Qt.Key_Escape) {
            if (level > 0) { const up = listAt(level - 1); openSub(level - 1, -1); up.focusRow(up.openRow < 0 ? up.step(-1, 1) : up.openRow) }
            else close(true)
        } else if (event.key === Qt.Key_Down) list.focusRow(list.step(at, 1))
        else if (event.key === Qt.Key_Up) list.focusRow(list.step(at < 0 ? 0 : at, -1))
        else if (event.key === Qt.Key_Home) list.focusRow(list.step(-1, 1))
        else if (event.key === Qt.Key_End) list.focusRow(list.step(0, -1))
        else if (event.key === Qt.Key_Right) {
            if (at >= 0 && list.rows[at].submenu && list.rows[at].enabled !== false) choose(level, at)
            else neighbour(1)
        } else if (event.key === Qt.Key_Left) {
            if (level > 0) { const up = listAt(level - 1); const back = path[level - 1]; openSub(level - 1, -1); up.focusRow(back) }
            else neighbour(-1)
        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
            if (at >= 0) choose(level, at)
        } else if (event.key === Qt.Key_F10) close(true)
        else if (event.text.length === 1 && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))) {
            typed += event.text.toLowerCase()
            typeReset.restart()
            const hit = list.rows.findIndex(r => !r.separator && r.text.toLowerCase().indexOf(typed) === 0)
            if (hit >= 0) list.focusRow(hit)
        } else event.accepted = false
    }
    Timer { id: typeReset; interval: 900; onTriggered: root.typed = "" }

    Component.onCompleted: {
        serial = isApp ? AppMenu.serial : 0
        if (isApp) AppMenu.aboutToShow(current)
        forceActiveFocus()
        refresh()
    }
    Connections {
        target: root.isApp ? AppMenu : StatusIcons
        function onRowsChanged() {
            // Lazy menus fill after they are shown. Another window's rows never replace these (targetLost).
            if (root.isApp && AppMenu.serial !== root.serial) return
            const fresh = root.rowsFor(root.current)
            if (JSON.stringify(fresh) === JSON.stringify(root.menuRows)) return
            const list = root.listAt(0)
            const at = list ? list.cursor() : -1
            root.menuRows = fresh
            root.path = []
            root.setLevels(1)
            Qt.callLater(() => { const l = root.listAt(0); if (l) l.focusRow(at >= 0 && at < l.rows.length ? at : l.step(-1, 1)) })
        }
    }

    // Beside the menu closes it; the bar's titles switch menus on hover.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        hoverEnabled: true
        function titleAt(x, y) {
            const inBar = root.atBottom ? y >= root.height - root.barHeight : y < root.barHeight
            if (!inBar || !root.isApp) return null
            return root.titles.find(t => x >= t.x && x < t.x + t.width) || null
        }
        onPositionChanged: (m) => { const t = titleAt(m.x, m.y); if (t) root.open(t.index) }
        onPressed: (m) => { const t = titleAt(m.x, m.y); if (t && t.index !== root.current) root.open(t.index); else root.close(false) }
        Accessible.ignored: true
    }
    // The open title stays marked in the bar.
    Repeater {
        model: root.titles
        Rectangle {
            required property var modelData
            visible: root.isApp && modelData.index === root.current
            x: modelData.x
            y: (root.atBottom ? root.height - root.barHeight : 0) + (root.barHeight - height) / 2
            width: modelData.width
            height: Math.min(root.barHeight - 8, 28)
            radius: Math.round(8 * Theme.radiusScale)
            color: Theme.pressed
        }
    }
    // So does the icon whose menu is open.
    Rectangle {
        objectName: "openIconMark"
        visible: !root.isApp
        x: root.anchorRight - width
        y: (root.atBottom ? root.height - root.barHeight : 0) + (root.barHeight - height) / 2
        width: 28
        height: Math.min(root.barHeight - 8, 28)
        radius: Math.round(8 * Theme.radiusScale)
        color: Theme.pressed
        opacity: 0.6
    }
    ListModel { id: depth; ListElement { level: 0 } }
    Repeater {
        id: levels
        model: depth
        delegate: Loader {
            id: slot
            required property int index
            sourceComponent: AppMenuList {
                level: slot.index
                rows: { root.menuRows; root.path; return root.rowsAt(slot.index) }
                openRow: root.path.length > slot.index ? root.path[slot.index] : -1
                maxHeight: root.height - root.barHeight - 12
                onEntered: (i) => root.openSub(slot.index, i)
                onTriggered: (i) => root.choose(slot.index, i)
            }
            readonly property var parentList: index > 0 ? root.listAt(index - 1) : null
            readonly property var parentSlot: index > 0 ? levels.itemAt(index - 1) : null
            readonly property var rect: root.titles.find(t => t.index === root.current)
            x: {
                const w = item ? item.width : 0
                if (index === 0) {
                    const want = root.isApp && rect ? rect.x : root.anchorRight - w
                    return Math.max(4, Math.min(root.width - w - 4, want))
                }
                if (!parentSlot || !parentList) return 0
                const right = parentSlot.x + parentList.width - 4
                return right + w <= root.width - 4 ? right : Math.max(4, parentSlot.x - w + 4)
            }
            y: {
                const h = item ? item.height : 0
                const lowest = root.atBottom ? root.height - root.barHeight - 4 - h : root.height - h - 4
                if (index === 0)
                    return root.atBottom ? Math.max(4, lowest) : root.barHeight + 4
                if (!parentSlot || !parentList) return 0
                return Math.max(4, Math.min(lowest, parentSlot.y + parentList.rowY(root.path[index - 1]) - 6))
            }
        }
    }
}
