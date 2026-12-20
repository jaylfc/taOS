// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.DesktopIcons

// The desktop's context menu on a short-lived overlay surface. `cur` is the cursor path: cur[L] is the highlighted
// row of level L; a submenu is open while cur goes one level deeper (-1 there: open, nothing highlighted yet).
// Keys: Up/Down/Home/End move, Right or Enter opens a submenu, Left or Escape closes one level, Enter runs a row,
// Space flips a switch and keeps the menu open, a typed letter jumps to the next row starting with it.
Item {
    id: menu
    property real anchorX: 0
    property real anchorY: 0
    property var rows: []
    property var keys: []
    property var cur: []
    property string confirmId: ""
    signal done()

    focus: true
    objectName: "desktop-menu"

    function rowsAt(path) {
        let r = menu.rows
        for (let i = 0; i < path.length; ++i) r = r[path[i]].rows
        return r
    }
    function hover(path, index, hasRows) {
        hoverOpen.stop()
        menu.cur = path.concat([index])
        if (hasRows) { hoverOpen.target = path.concat([index, -1]); hoverOpen.restart() }
    }
    Timer {
        id: hoverOpen
        property var target: []
        interval: 200
        onTriggered: menu.cur = target
    }
    function activate(path, index) {
        const r = rowsAt(path)[index]
        if (!r || r.kind === "separator") return
        if (r.kind === "submenu") { if (r.enabled !== false) menu.cur = path.concat([index, 0]); return }
        if (r.enabled === false) return
        if (r.confirm === "inline" && menu.confirmId !== r.id) { menu.confirmId = r.id; return }
        Desk.runRow(r.id, menu.keys)
        if (r.keepOpen) { menu.rows = Desk.menuRows(menu.keys); return }
        menu.done()
    }
    function step(delta) {
        const level = Math.max(0, cur.length - 1)
        const path = cur.slice(0, level)
        const list = rowsAt(path)
        let i = cur.length === 0 || cur[level] === -1 ? (delta > 0 ? -1 : list.length) : cur[level]
        for (let n = 0; n < list.length; ++n) {
            i = (i + delta + list.length) % list.length
            if (list[i].kind !== "separator") break
        }
        menu.cur = path.concat([i])
    }

    MouseArea {   // a press outside the menu closes it, like everywhere else
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: menu.done()
    }
    MenuPanel {
        id: top
        menu: menu
        rows: menu.rows
        path: []
        // opens rightwards from the pointer, or leftwards (ending at it) when it would cross the right edge
        x: menu.anchorX + 2 + width + 8 > menu.width ? Math.max(8, menu.anchorX - width - 2) : Math.max(8, menu.anchorX + 2)
        y: menu.anchorY + height + 8 > menu.height ? Math.max(8, menu.anchorY - height - 2) : menu.anchorY + 2
        absX: x
        absY: y
        opacity: 0
        Component.onCompleted: opacity = 1
        Behavior on opacity { enabled: !Theme.reduceMotion; NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
    }

    Keys.onPressed: (e) => {
        const level = Math.max(0, cur.length - 1)
        e.accepted = true
        if (e.key === Qt.Key_Down) step(1)
        else if (e.key === Qt.Key_Up) step(-1)
        else if (e.key === Qt.Key_Home) { menu.cur = cur.slice(0, level).concat([-1]); step(1) }
        else if (e.key === Qt.Key_End) { menu.cur = cur.slice(0, level).concat([-1]); step(-1) }
        else if (e.key === Qt.Key_Escape || e.key === Qt.Key_Left) {
            if (cur.length > 1) menu.cur = cur.slice(0, cur.length - 1)
            else if (e.key === Qt.Key_Escape) menu.done()
        } else if (e.key === Qt.Key_Right || e.key === Qt.Key_Return || e.key === Qt.Key_Enter || e.key === Qt.Key_Space) {
            if (cur.length === 0 || cur[level] < 0) { step(1); return }
            const r = rowsAt(cur.slice(0, level))[cur[level]]
            if (e.key === Qt.Key_Right && r.kind !== "submenu") return
            activate(cur.slice(0, level), cur[level])
        } else if (e.text.length === 1 && e.text.trim() !== "") {
            const path = cur.slice(0, level), list = rowsAt(path)
            const from = cur.length ? cur[level] : -1
            for (let n = 1; n <= list.length; ++n) {
                const i = (from + n + list.length) % list.length
                if ((list[i].text || "").toLowerCase().startsWith(e.text.toLowerCase())) { menu.cur = path.concat([i]); break }
            }
        } else e.accepted = false
    }
}
