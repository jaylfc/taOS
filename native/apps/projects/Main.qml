// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Projects 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Projects: the live board of cards. A thin face over BoardEngine, which holds every list, the event stream,
// the optimistic moves and the read cache. Wide windows get the sidebar, the board and the card inspector;
// phones get one column at a time, sheets and a bottom bar.
TaosWindow {
    id: win
    width: 1280
    height: 820
    minimumWidth: 360
    minimumHeight: 460
    title: qsTr("Projects")
    objectName: "projectsWindow"

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool narrow: width < 700
    readonly property bool mid: width >= 700 && width < 900
    property alias engine: board
    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    BoardEngine {
        id: board
        objectName: "engine"
        running: win.signedIn
        windowActive: win.active
    }

    Component.onCompleted: { board.applyArguments(Taos.arguments); takePanelFlag(Taos.arguments) }
    Connections {
        target: Taos
        function onActivated(args) { board.applyArguments(args); win.takePanelFlag(args) }
    }

    SignInForm { anchors.fill: parent; visible: !win.signedIn; appName: qsTr("Projects") }

    Loader {
        id: desktop
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        active: win.signedIn && !win.narrow
        visible: active
        sourceComponent: DesktopLayout { engine: board; mid: win.mid; onMembersRequested: members.open() }
    }
    Loader {
        id: phone
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        active: win.signedIn && win.narrow
        visible: active
        sourceComponent: PhoneLayout { engine: board; onMembersRequested: members.open() }
    }

    // The project's members and agent invites: a dialog, or a sheet on a phone. `--members` opens it and
    // `--invite` opens it on "Invite an agent", once the board is up.
    MembersPanel {
        id: members
        parent: C.Overlay.overlay
        sheet: win.narrow
        projectId: board.myWork ? "" : board.selectedProjectId
        projectName: board.selectedProjectName
    }
    property string startPanel: ""
    function takePanelFlag(args) {
        startPanel = args.indexOf("--invite") >= 0 ? "invite" : args.indexOf("--members") >= 0 ? "list" : ""
        if (startPanel !== "") panelTimer.restart()
    }
    Timer {
        id: panelTimer
        interval: 700
        onTriggered: {
            if (win.startPanel === "") return
            if (board.state !== "ready") { restart(); return }
            if (members.projectId === "") { win.startPanel = ""; return }   // My work: no project to show
            members.open()
            if (win.startPanel === "invite") members.view = "invite"
            win.startPanel = ""
        }
    }

    // a move or refusal is spoken for the screen reader
    Connections {
        target: board
        function onAnnounce(text) { announcer.text = text }
    }
    TaosText {
        id: announcer
        width: 1; height: 1
        opacity: 0
        Accessible.ignored: false
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
}
