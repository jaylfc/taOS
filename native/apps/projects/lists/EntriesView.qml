// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// The entries of the chosen list, in their stored order. The rows are replaced on every change, so the keyboard
// stays on the row it was on, and the arrows carry on from there.
ListView {
    id: entryList
    objectName: "entryList"
    required property var engine
    property bool narrow: false
    signal removeAsked(string entryId)

    /// The entry row the keyboard was last on.
    property string entryFocusId: ""
    /// True from a tick until the focus is put back, so the row that gets it meanwhile is not remembered.
    property bool entryFocusHeld: false

    clip: true
    spacing: 0
    boundsBehavior: Flickable.StopAtBounds
    keyNavigationEnabled: true
    model: engine.entries
    C.ScrollBar.vertical: TaosScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined }
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Entries")

    function restoreEntryFocus() {
        entryList.entryFocusHeld = false
        if (entryList.entryFocusId === "")
            return
        const f = entryList.Window.window ? entryList.Window.window.activeFocusItem : null
        // only when the focus fell back to the list itself or to nothing, not when it moved to a field
        if (f && f !== entryList && !(f.objectName && f.objectName.indexOf("entryRow-") === 0))
            return
        if (f && f.objectName === "entryRow-" + entryList.entryFocusId)
            return
        for (let i = 0; i < entryList.count; ++i) {
            const it = entryList.itemAtIndex(i)
            if (it && it.objectName === "entryRow-" + entryList.entryFocusId) {
                entryList.currentIndex = i
                it.forceActiveFocus()
                return
            }
        }
    }

    Connections {
        target: entryList.engine
        function onEntriesChanged() {
            entryList.entryFocusHeld = true
            entryFocusBack.restart()
        }
    }
    Timer {
        id: entryFocusBack
        interval: 0
        onTriggered: entryList.restoreEntryFocus()
    }
    delegate: EntryRow {
        required property var modelData
        entry: modelData
        narrow: entryList.narrow
        onTickRequested: (done) => {
            // remember this row before the tick replaces the rows
            entryList.entryFocusId = modelData.id
            entryList.entryFocusHeld = true
            entryList.engine.setDone(modelData.id, done)
        }
        onRemoveAsked: entryList.removeAsked(modelData.id)
        onFocusTaken: if (!entryList.entryFocusHeld) entryList.entryFocusId = modelData.id
    }
}
