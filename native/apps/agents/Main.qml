// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Agents: the agents deployed for you, where each one runs and what state it is
// in. A face over the AgentDirectory engine; everything shown is the
// controller's state, fetched through the foundation client and refreshed while
// the window is up. Operate-mode UI: tokens only, words for every state.
TaosWindow {
    id: win
    width: 1240
    height: 800
    minimumWidth: 360
    minimumHeight: 440
    title: qsTr("Agents")
    objectName: "agentsWindow"

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool narrow: Look.isCompact(width)
    property alias dir: dir
    property string selected: ""
    property string pendingOpen: ""
    property string toastText: ""
    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    AgentDirectory {
        id: dir
        objectName: "directory"
        session: Taos.session
        running: win.signedIn && win.visible
        onLaunchFailed: (text) => win.showToast(text)
        onStateChanged: { win.resolvePending(); Qt.callLater(win.openPendingMenu) }
    }

    function showToast(text) { toastText = text; toastTimer.restart() }
    Timer { id: toastTimer; interval: 4500; onTriggered: win.toastText = "" }

    // --agent <name> or --agent=<name>, on start and on a second launch
    function agentFrom(args) {
        for (let i = 0; i < args.length; i++) {
            if (args[i] === "--agent" && i + 1 < args.length) return args[i + 1]
            if (args[i].indexOf("--agent=") === 0) return args[i].substring(8)
        }
        return ""
    }
    function open(name) {
        if (name === "") return
        pendingOpen = name
        resolvePending()
    }
    function resolvePending() {
        if (pendingOpen === "") return
        if (pendingOpen === "taos-agent" || dir.agent(pendingOpen).name !== undefined) {
            selected = pendingOpen; pendingOpen = ""
        } else if (dir.loaded) {
            showToast(qsTr("No agent named %1 in your list.").arg(pendingOpen)); pendingOpen = ""
        }
    }
    // --filters opens the filter menu once the list is there
    property bool filtersPending: Taos.arguments.indexOf("--filters") >= 0
    function openPendingMenu() { if (filtersPending && dir.loaded) { filtersPending = false; side.openMenu() } }
    Component.onCompleted: open(agentFrom(Taos.arguments))
    Connections {
        target: Taos
        function onActivated(args) { win.open(win.agentFrom(args)); win.raise(); win.requestActivate() }
    }

    Shortcut { sequences: ["Ctrl+F", "/"]; onActivated: side.focusSearch() }
    Shortcut { sequences: ["Ctrl+R", "F5"]; onActivated: dir.refresh() }
    Shortcut { sequence: "Escape"; enabled: win.narrow && win.selected !== "" && !side.menuOpen; onActivated: win.selected = "" }

    SignInForm { anchors.fill: parent; visible: !win.signedIn; appName: qsTr("Agents") }

    RowLayout {
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        visible: win.signedIn
        spacing: 0

        AgentSide {
            id: side
            Layout.fillHeight: true
            Layout.fillWidth: win.narrow
            Layout.preferredWidth: implicitWidth
            visible: !win.narrow || win.selected === ""
            dir: dir
            selected: win.selected
            onChosen: (name) => win.selected = name
        }

        Item {
            Layout.fillHeight: true
            Layout.fillWidth: true
            visible: !win.narrow || win.selected !== ""
            DetailPane {
                objectName: "detail"
                anchors.fill: parent
                visible: win.selected !== ""
                dir: dir
                agentName: win.selected
                narrow: win.narrow
                onBack: win.selected = ""
            }
            EmptyState {
                anchors.centerIn: parent
                width: parent.width - Look.space5
                visible: win.selected === "" && !win.narrow && dir.errorText === ""
                glyph: "info"
                title: qsTr("Select an agent")
                detail: qsTr("Its state, where it runs and its controls appear here.")
            }
        }
    }

    // transient message (a launch that failed, an unknown --agent)
    Rectangle {
        objectName: "toast"
        visible: win.toastText !== ""
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 20 }
        width: Math.min(parent.width - 32, toastLabel.implicitWidth + 32); height: 36; radius: 18
        color: Look.raised; border.width: 1; border.color: Look.hairline
        Accessible.role: Accessible.AlertMessage; Accessible.name: win.toastText
        TaosText { id: toastLabel; anchors.centerIn: parent; text: win.toastText; font.pixelSize: Look.body
                   elide: Text.ElideRight; width: parent.width - 32 }
    }
}
