// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// What can be done with a conversation: open, mute, look at its agent, delete. A deleted chat stands under
// "Archived", where it can be restored or erased. `error` is what the last choice could not do.
Item {
    id: root
    required property var engine
    property string channelId: ""
    property string channelName: ""
    property string agent: ""
    property bool muted: false
    property Item rowItem: null
    property string error: ""
    signal chosen()

    function openFor(model, item, point) {
        channelId = model.channelId
        channelName = model.name
        agent = model.agent
        muted = model.muted
        rowItem = item
        error = ""
        const archived = model.section === "Archived"
        const opts = [{ id: "open", text: qsTr("Open"), glyph: "message" }]
        if (!archived)
            opts.push({ id: "mute", text: muted ? qsTr("Unmute") : qsTr("Mute"), glyph: muted ? "bell" : "bell-off" })
        if (!archived && agent !== "") {
            opts.push({ id: "info", text: qsTr("Agent info"), glyph: "info" })
            opts.push({ id: "settings", text: qsTr("Agent settings"), glyph: "sliders" })
        }
        if (archived && model.canDelete)
            opts.push({ id: "restore", text: model.withAgent ? qsTr("Restore chat and agent") : qsTr("Restore"), glyph: "undo" })
        if (model.canDelete)
            opts.push(archived ? { id: "erase", text: qsTr("Delete for ever"), glyph: "trash", danger: true }
                               : { id: "delete", text: qsTr("Delete chat"), glyph: "trash", danger: true })
        menu.options = opts.map(o => Object.assign({ enabled: true, reason: "" }, o))
        menu.openAt(item, point)
    }
    function focusRow() { if (rowItem) rowItem.forceActiveFocus(Qt.TabFocusReason) }

    function run(id) {
        if (id === "open") { root.chosen(); root.engine.openChannel(root.channelId); return }
        if (id === "info") { info.show(root.agent); return }
        if (id === "delete" || id === "erase") { confirm.erase = id === "erase"; confirm.open(); return }
        focusRow()
        if (id === "mute") root.engine.setNotificationLevel(root.channelId, root.muted ? "all" : "muted")
        else if (id === "settings") root.engine.openAgentSettings(root.agent)
        else if (id === "restore") root.engine.restoreChannel(root.channelId)
    }

    MoveMenu {
        id: menu
        objectName: "channelMenu"
        property string next: ""          // done when the menu is gone: while it fades it would take the focus away again
        parent: root.parent
        margins: sheet ? 0 : 8
        heading: sheet ? root.channelName : ""
        sheet: parent ? Look.phoneRoom(parent.Window.width) : false
        onChosen: (id) => { if (visible) next = id; else root.run(id) }
        onClosed: {
            const id = next
            next = ""
            if (id === "") root.focusRow(); else root.run(id)
        }
    }

    AgentInfoSheet {
        id: info
        engine: root.engine
        parent: root.parent
        onClosed: root.focusRow()
    }

    ConfirmSheet {
        id: confirm
        objectName: "chatConfirm"
        property bool erase: false
        title: erase ? qsTr("Delete chat for ever") : qsTr("Delete chat")
        detail: erase ? qsTr("Delete \u201c%1\u201d for ever? All its messages are erased. This cannot be undone.").arg(root.channelName)
                      : qsTr("Delete the chat \u201c%1\u201d? It moves to Archived with all its messages, and you can restore it there.").arg(root.channelName)
        confirmText: erase ? qsTr("Delete for ever") : qsTr("Delete chat")
        destructive: true
        onClosed: root.focusRow()
        onAccepted: {
            if (erase) root.engine.deleteArchivedChannel(root.channelId)
            else root.engine.archiveChannel(root.channelId)
            close()
        }
    }

    Connections {
        target: root.engine
        function onRowActionFinished(id, ok, words) { root.error = words }
    }
}
