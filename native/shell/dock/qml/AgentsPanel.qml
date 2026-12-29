// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock
import "qrc:/taos/agents"

// The agents panel above the agents island: who is there, who waits for an answer, what each does, and what can be
// done with it. The words for states, steps and actions are the Agents app's own (Tone). The keyboard cursor is kept
// by agent name, so that it stays on its agent when the lines move.
FocusScope {
    id: root
    objectName: "dockAgents"
    property real anchorX: 0
    property real anchorY: 0
    property string edge: "bottom"
    property real clearance: 34
    property string curName: ""          // "" is the header
    property string curId: "app"
    property bool keys: Dock.keyboardActive   // the focus ring shows once the keyboard is used
    property string menuFor: ""          // the line whose right-click menu is open
    property point menuAt
    property int menuIndex: 0
    readonly property var rows: Agents.rows
    readonly property var menuRow: rows.find(r => r.name === menuFor) || null

    focus: true
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Agents")

    // The controls of one line, left to right. While it asks about stopping, only the two answers.
    function ids(r) {
        if (r.confirm) return ["cancel", "confirm"]
        var out = r.actions.slice()
        if (Agents.canMessage) out.push("message")
        if (r.own) out.push("open")
        return out
    }
    function word(id, title) {
        if (id === "message") return qsTr("Message %1").arg(title)
        if (id === "open") return qsTr("Open %1 in Agents").arg(title)
        if (id === "cancel") return qsTr("Do not stop %1").arg(title)
        if (id === "confirm") return qsTr("Stop %1").arg(title)
        return qsTr("%1 %2").arg(Tone.actionLabel(id)).arg(title)
    }
    function stateWords(r) {
        if (r.busy !== "") return qsTr("%1...").arg(r.busy)
        if (r.waiting) return qsTr("Waiting for your answer")
        if (r.state === "running" || !r.state) {
            if (r.mood === "working") return qsTr("Working")
            if (r.mood === "idle") return qsTr("Idle")
            if (r.mood === "paused") return qsTr("Paused")
            if (r.mood === "offline") return qsTr("Offline")
        }
        return Tone.stateLabel(r.state)
    }
    function doing(r) {
        if (r.now !== "") return Tone.activityLabel(r.now)
        if (!r.own) return qsTr("Cannot be paused or stopped from here")
        return ""
    }
    function press(name, id) {
        if (id === "app") Agents.openApp()
        else if (id === "retry") Agents.retry()
        else if (id === "message") Agents.message(name)
        else if (id === "open") Agents.openAgent(name)
        else if (id === "cancel") { curName = name; curId = "stop"; Agents.cancelStop() }
        else if (id === "confirm") { curName = name; curId = "open"; Agents.confirmStop(name) }
        else {
            curName = name
            curId = id === "stop" ? "cancel" : id     // the safe answer first
            Agents.act(name, id)
        }
    }
    // Every control in reading order: [name, id].
    function order() {
        var out = [["", "app"]]
        if (Agents.notice !== "" && Agents.status !== "loading" && Agents.status !== "signedout") out.push(["", "retry"])
        for (var i = 0; i < rows.length; ++i)
            for (var j = 0, c = ids(rows[i]); j < c.length; ++j) out.push([rows[i].name, c[j]])
        return out
    }
    function at() {
        var o = order()
        for (var i = 0; i < o.length; ++i) if (o[i][0] === curName && o[i][1] === curId) return i
        return -1
    }
    function set(name, id) { curName = name; curId = id; keys = true }
    function step(d) {
        var o = order(), i = at()
        var n = o[i < 0 ? 0 : (i + d + o.length) % o.length]
        set(n[0], n[1])
    }
    function stepLine(d) {
        var names = rows.map(r => r.name)
        var i = names.indexOf(curName) + d
        if (i < 0) { set("", "app"); return }
        var r = rows[Math.min(i, rows.length - 1)]
        if (!r) return
        var c = ids(r)
        set(r.name, c.indexOf(curId) >= 0 ? curId : c[0])
    }
    function openMenu(name, x, y) {
        var r = rows.find(row => row.name === name)
        if (!r || ids(r).length === 0) return
        menuFor = name
        menuAt = Qt.point(x, y)
        menuIndex = 0
    }
    function choose(i) {
        var name = menuFor, id = ids(menuRow)[i]
        menuFor = ""
        press(name, id)
    }
    function handle(e) {
        var k = e.key
        if (menuRow) {
            var n = ids(menuRow).length
            if (k === Qt.Key_Escape) menuFor = ""
            else if (k === Qt.Key_Down || k === Qt.Key_Tab) menuIndex = (menuIndex + 1) % n
            else if (k === Qt.Key_Up || k === Qt.Key_Backtab) menuIndex = (menuIndex + n - 1) % n
            else if (k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Space) choose(menuIndex)
            return
        }
        if (k === Qt.Key_Escape) {
            if (rows.some(r => r.confirm)) Agents.cancelStop()
            else Dock.closeMenu()
        } else if (k === Qt.Key_Tab || k === Qt.Key_Right) step(1)
        else if (k === Qt.Key_Backtab || k === Qt.Key_Left) step(-1)
        else if (k === Qt.Key_Down) stepLine(1)
        else if (k === Qt.Key_Up) stepLine(-1)
        else if (k === Qt.Key_Menu || (k === Qt.Key_F10 && (e.modifiers & Qt.ShiftModifier)))
            openMenu(curName, panel.x + 60, panel.y + 80)
        else if ((k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Space) && !e.isAutoRepeat) {
            keys = true
            if (at() >= 0) press(curName, curId)
        }
    }
    Keys.onPressed: (e) => { handle(e); e.accepted = true }

    Component.onCompleted: { forceActiveFocus(); Agents.opened() }
    Component.onDestruction: Agents.closed()

    Connections {
        target: Agents
        function onRefused(text) { Dock.announce(panel, text) }
    }

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: Dock.closeMenu()
        Accessible.ignored: true
    }

    Item {
        id: panel
        objectName: "glassPanel"
        property real radius: Math.round(28 * Theme.radiusScale)
        width: Math.min(400, root.width - 24)
        height: Math.min(root.height - (root.edge === "bottom" || root.edge === "top" ? root.clearance : 0) - 24,
                         list.implicitHeight + 72)
        x: root.edge === "left" ? root.anchorX + root.clearance
         : root.edge === "right" ? root.anchorX - root.clearance - width
         : Math.max(12, Math.min(root.width - width - 12, root.anchorX - width / 2))
        y: root.edge === "bottom" ? Math.max(12, root.anchorY - root.clearance - height)
         : root.edge === "top" ? root.anchorY + root.clearance
         : Math.max(12, Math.min(root.height - height - 12, root.anchorY - height / 2))

        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; Accessible.ignored: true }
        DockGlass { anchors.fill: parent; customRadius: 28; shaped: false }

        Item {
            id: head
            x: 16; y: 14
            width: parent.width - 32
            height: 34
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Agents")
                color: Theme.text
                font.family: Theme.fontStack
                font.pixelSize: Theme.fontSize + 3
                font.weight: Font.DemiBold
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            DockButton {
                objectName: "agentsOpenApp"
                anchors.right: parent.right
                text: qsTr("Open Agents")
                border.width: root.keys && root.curName === "" && root.curId === "app" ? 2 : 0
                onClicked: root.press("", "app")
                Keys.onPressed: (e) => { root.handle(e); e.accepted = true }
            }
        }

        Flickable {
            id: flick
            objectName: "agentsScroll"
            x: 12
            y: 58
            width: parent.width - 24
            height: parent.height - y - 12
            contentWidth: width
            contentHeight: list.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            function show(item) {
                var y = item.mapToItem(list, 0, 0).y
                if (y < contentY) contentY = y
                else if (y + item.height > contentY + height) contentY = y + item.height - height
            }

            Column {
                id: list
                width: flick.width
                spacing: 8

                // Loading, not signed in, not reachable, not allowed, none: each in a sentence.
                Column {
                    visible: Agents.notice !== ""
                    width: parent.width
                    spacing: 10
                    Text {
                        objectName: "agentsNotice"
                        x: 6
                        width: parent.width - 12
                        text: Agents.notice
                        textFormat: Text.PlainText
                        wrapMode: Text.WordWrap
                        color: Theme.textSecondary
                        font.family: Theme.fontStack
                        font.pixelSize: Theme.fontSize + 1
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text
                    }
                    DockButton {
                        objectName: "agentsRetry"
                        visible: Agents.status !== "loading" && Agents.status !== "signedout"
                        x: 6
                        text: qsTr("Try again")
                        border.width: root.keys && root.curName === "" && root.curId === "retry" ? 2 : 0
                        onClicked: root.press("", "retry")
                        Keys.onPressed: (e) => { root.handle(e); e.accepted = true }
                    }
                }

                Repeater {
                    model: root.rows.length
                    delegate: AgentLine {
                        required property int index
                        width: list.width
                        panel: root
                        row: root.rows[index] || null
                        onShowMe: (item) => flick.show(item)
                    }
                }
            }
        }
    }

    AgentsMenu {
        panel: root
    }
}
