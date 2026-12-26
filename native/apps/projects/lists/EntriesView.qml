// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// The entries of the chosen list, in their stored order. One editor and one menu serve every row. They keep
// the entry's id and the drafts across a refresh, and close with one plain line only when that entry is gone.
// The keyboard goes back to the row afterwards.
ListView {
    id: entryList
    objectName: "entryList"
    required property var engine
    property bool narrow: false
    signal removeAsked(string entryId)

    readonly property bool editorOpen: editor.visible
    readonly property bool menuOpen: menu.visible
    property string entryFocusId: ""
    property bool entryFocusHeld: false
    property bool focusBackNow: false
    property string editingId: ""
    property string menuKind: ""

    clip: true
    spacing: 0
    boundsBehavior: Flickable.StopAtBounds
    keyNavigationEnabled: true
    model: entryList.engine ? entryList.engine.visibleEntries : entryList.engine.entries
    C.ScrollBar.vertical: TaosScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined }
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Entries")

    function restoreEntryFocus() {
        const force = entryList.focusBackNow
        entryList.entryFocusHeld = false
        // a refresh rebuilds the rows while the editor is open: the keyboard stays in the editor
        if ((entryList.editorOpen || entryList.menuOpen) && !force)
            return
        if (entryList.entryFocusId === "") {
            entryList.focusBackNow = false
            return
        }
        const f = entryList.Window.window ? entryList.Window.window.activeFocusItem : null
        if (!force && f && f !== entryList && !(f.objectName && String(f.objectName).indexOf("entryRow-") === 0))
            return
        if (f && f.objectName === "entryRow-" + entryList.entryFocusId) {
            entryList.focusBackNow = false
            return
        }
        for (let i = 0; i < entryList.count; ++i) {
            const it = entryList.itemAtIndex(i)
            if (it && it.objectName === "entryRow-" + entryList.entryFocusId) {
                entryList.currentIndex = i
                it.forceActiveFocus()
                entryList.focusBackNow = false
                return
            }
        }
        // the row is rebuilt on the next tick; keep the force so that pass still returns the keyboard
        if (!force)
            entryList.focusBackNow = false
    }

    function entryById(id) {
        const rows = entryList.engine ? entryList.engine.entries : []
        for (let i = 0; i < rows.length; ++i)
            if (rows[i].id === id)
                return rows[i]
        return null
    }

    function statusOptions() {
        return [
            { value: "new", text: qsTr("new") },
            { value: "seen", text: qsTr("seen") },
            { value: "actioned", text: qsTr("actioned") },
            { value: "discuss", text: qsTr("discuss") }
        ]
    }

    function categoryOptions(entry) {
        const out = []
        const seen = {}
        function add(value, text) {
            const key = String(value)
            if (seen[key])
                return
            seen[key] = true
            out.push({ value: value, text: text })
        }
        const own = entry && entry.category ? String(entry.category) : ""
        if (own !== "")
            add(own, own)
        const cats = entryList.engine && entryList.engine.categories ? entryList.engine.categories : []
        for (let i = 0; i < cats.length; ++i)
            if (cats[i])
                add(String(cats[i]), String(cats[i]))
        add("", qsTr("No category"))
        return out
    }

    function openEditor(entry) {
        if (!entry || entry.pending)
            return
        if (menu.visible)
            menu.close()
        entryList.entryFocusId = entry.id
        entryList.editingId = entry.id
        editor.loadEntry(entry)
        editor.open()
    }

    function openMenu(entry, kind) {
        if (!entry || entry.pending)
            return
        entryList.entryFocusId = entry.id
        entryList.menuKind = kind
        if (kind === "move") {
            menu.objectName = "moveMenu-" + entry.id
            menu.itemPrefix = "moveItem-" + entry.id + "-"
            menu.heading = qsTr("Move")
            menu.currentValue = ""
            menu.options = [
                { value: "up", text: qsTr("Move up") },
                { value: "down", text: qsTr("Move down") }
            ]
        } else if (kind === "status") {
            menu.objectName = "statusMenu-" + entry.id
            menu.itemPrefix = "statusItem-" + entry.id + "-"
            menu.heading = qsTr("Status")
            menu.currentValue = entry.status !== undefined ? entry.status : "new"
            menu.options = entryList.statusOptions()
        } else {
            menu.objectName = "categoryMenu-" + entry.id
            menu.itemPrefix = "categoryItem-" + entry.id + "-"
            menu.heading = qsTr("Category")
            menu.currentValue = entry.category !== undefined && entry.category !== null ? String(entry.category) : ""
            menu.options = entryList.categoryOptions(entry)
        }
        menu.sheet = entryList.narrow
        entryList.placeMenu(entry.id)
        menu.open()
    }

    // Drop the menu from the row, on the entries, not over the project sidebar.
    function placeMenu(entryId) {
        menu.anchorX = -1
        menu.anchorY = -1
        if (entryList.narrow || !menu.parent)
            return
        for (let i = 0; i < entryList.count; ++i) {
            const it = entryList.itemAtIndex(i)
            if (!it || it.objectName !== "entryRow-" + entryId)
                continue
            const p = it.mapToItem(menu.parent, it.width, it.height)
            menu.anchorX = p.x - menu.width
            menu.anchorY = p.y + Look.space1
            return
        }
    }

    Connections {
        target: entryList.engine
        function onEntriesChanged() {
            entryList.entryFocusHeld = true
            entryFocusBack.restart()
            if (editor.visible && entryList.editingId !== "" && !entryList.entryById(entryList.editingId)) {
                editor.dismissBecauseGone = true
                editor.close()
            }
        }
    }
    Timer {
        id: entryFocusBack
        interval: 0
        onTriggered: entryList.restoreEntryFocus()
    }

    EntryDetails {
        id: editor
        engine: entryList.engine
        narrow: entryList.narrow
        onEditClosed: {
            entryList.focusBackNow = true
            entryList.restoreEntryFocus()
        }
    }
    EntryMenu {
        id: menu
        onChosen: function (value) {
            const id = entryList.entryFocusId
            if (id === "" || !entryList.engine)
                return
            if (entryList.menuKind === "status")
                entryList.engine.setEntry(id, ({ status: value }))
            else if (entryList.menuKind === "category")
                entryList.engine.setEntry(id, ({ category: value }))
            else if (value === "up")
                entryList.engine.moveEntry(id, true)
            else if (value === "down")
                entryList.engine.moveEntry(id, false)
        }
        onClosed: {
            entryList.focusBackNow = true
            entryList.restoreEntryFocus()
        }
    }

    delegate: EntryRow {
        required property var modelData
        entry: modelData
        narrow: entryList.narrow
        onTickRequested: (done) => {
            entryList.entryFocusId = modelData.id
            entryList.entryFocusHeld = true
            entryList.engine.setDone(modelData.id, done)
        }
        onRemoveAsked: entryList.removeAsked(modelData.id)
        onEditAsked: entryList.openEditor(modelData)
        onStatusAsked: entryList.openMenu(modelData, "status")
        onCategoryAsked: entryList.openMenu(modelData, "category")
        onMoveRequested: (up) => entryList.engine.moveEntry(modelData.id, up)
        onFocusTaken: if (!entryList.entryFocusHeld) entryList.entryFocusId = modelData.id
    }
}
