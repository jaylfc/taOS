// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import "overview" as Overview
import "messages" as Messages
import "files" as Files
import "canvas" as Canvas
import "lists" as Lists
import "notes" as Notes
import "routines" as Routines
import "decisions" as Decisions
import "activity" as Activity
import "timeline" as Timeline
import "members" as Members
import "settings" as Settings

// The project's tabs. `all` lists every TabInfo; only the ready ones show. Board is built in: always there, and
// first unless Overview is ready. `currentId` is the tab on screen.
QtObject {
    id: root
    objectName: "tabRegistry"

    property QtObject overview: Overview.TabInfo {}
    property QtObject messages: Messages.TabInfo {}
    property QtObject files: Files.TabInfo {}
    property QtObject canvas: Canvas.TabInfo {}
    property QtObject lists: Lists.TabInfo {}
    property QtObject notes: Notes.TabInfo {}
    property QtObject routines: Routines.TabInfo {}
    property QtObject decisions: Decisions.TabInfo {}
    property QtObject activity: Activity.TabInfo {}
    property QtObject timeline: Timeline.TabInfo {}
    property QtObject members: Members.TabInfo {}
    property QtObject settings: Settings.TabInfo {}
    property var all: [overview, messages, files, canvas, lists, notes, routines, decisions, activity, timeline, members, settings]

    readonly property QtObject boardInfo: QtObject {
        readonly property string id: "board"
        property string title: qsTr("Board")
        property string glyph: "columns"
        property int order: 10
    }
    function rank(t) { return t.id === "overview" ? 0 : t.id === "board" ? 1 : 2 }
    readonly property var tabs: [boardInfo].concat(Array.from(all).filter(t => t.ready))
                                .sort((a, b) => rank(a) - rank(b) || a.order - b.order)
    readonly property var ids: tabs.map(t => t.id)
    property string currentId: "board"
    onIdsChanged: if (ids.indexOf(currentId) < 0) currentId = "board"

    signal picked(string id)   // chosen by the person: worth remembering

    function show(id) { if (ids.indexOf(id) >= 0) currentId = id }
    function pick(id) {
        if (ids.indexOf(id) < 0) return
        currentId = id
        picked(id)
    }
    function step(d) { pick(ids[(ids.indexOf(currentId) + d + ids.length) % ids.length]) }
    function pickAt(i) { if (i < ids.length) pick(ids[i]) }
}
