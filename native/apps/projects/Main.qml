// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Projects 1.0
import Taos.Style 1.0
import Taos.Apps 1.0
import "create"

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
    property alias tabRegistry: registry
    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    BoardEngine {
        id: board
        objectName: "engine"
        running: win.signedIn
        windowActive: win.active
    }

    // Signed out, or the session ended: the window keeps nothing of that person. The board engine clears itself
    // when it stops running and the tab pages are unloaded below. One thing waits, unseen, for the person who wrote it:
    // note text that was not saved (notes/README.md). A launch made while signed out is kept.
    onSignedInChanged: if (!signedIn) forgetPerson(); else Qt.callLater(openWantedForm)
    function forgetPerson() {
        newProject.close()
        newProjectWanted = false
        members.close()
        panelTimer.stop()
        startPanel = ""
        lastCard = ""
        cardBehindTab = ""
        announcer.text = ""
        projectContext.forget()
    }

    Component.onCompleted: { openArguments(Taos.arguments); takePanelFlag(Taos.arguments) }
    Connections {
        target: Taos
        function onActivated(args) { win.openArguments(args); win.takePanelFlag(args) }
    }

    // ---- the project's tabs ----------------------------------------------------------------------
    ProjectContext {
        id: projectContext
        objectName: "projectContext"
        property string shownProject: ""
        projectId: board.myWork ? "" : board.selectedProjectId
        onProjectChanged: if (projectId !== shownProject) { shownProject = projectId; win.openTab() }
    }
    TabRegistry {
        id: registry
        onPicked: (id) => projectContext.rememberTab(id)
        onIdsChanged: win.openTab()
        onCurrentIdChanged: Qt.callLater(win.focusContent)
    }
    // `--new-project`: the form opens once there is a person to make the project for
    property bool newProjectWanted: false
    function openWantedForm() {
        if (!newProjectWanted || !signedIn) return
        newProjectWanted = false
        startNewProject()
    }
    function startNewProject() {
        if (!signedIn || newProject.visible) return
        members.close()
        newProject.open()
    }
    property string lastCard: ""
    property string cardBehindTab: ""   // `--tab x --card y`: the tab was asked for, so the card waits on the board
    function openArguments(args) {
        const flag = (name) => { const i = args.indexOf(name); return i >= 0 && i + 1 < args.length ? args[i + 1] : "" }
        cardBehindTab = flag("--tab") !== "" ? flag("--card") : ""
        const decides = projectContext.takeArguments(args)
        board.applyArguments(args)
        if (decides && projectContext.launchPending()) openTab()
        if (args.indexOf("--new-project") >= 0) { newProjectWanted = true; Qt.callLater(openWantedForm) }
    }
    function openTab() { registry.currentId = projectContext.openingTab(registry.ids) }
    function focusContent() {
        const layout = win.narrow ? null : desktop.item
        if (newProject.visible || !layout || layout.stripFocused) return
        if (registry.currentId === "board") layout.focusBoard()
        else pageHost.forceActiveFocus()
    }
    Connections {
        target: board
        // a card opened from anywhere (the jump palette, a notification) is shown on the board
        function onSelectedChanged() {
            const id = board.selectedCardId
            if (id !== "" && id !== win.lastCard && id !== win.cardBehindTab) registry.show("board")
            win.lastCard = id
        }
        function onStateChanged() { if (board.state === "ready" && !board.stale && projectContext.state === "error") projectContext.refresh() }
    }

    readonly property bool tabKeys: win.signedIn && projectContext.projectId !== "" && !members.visible && !newProject.visible
                                    && !(win.narrow && board.selectedCardId !== "")
    Shortcut { sequences: ["Ctrl+Shift+N"]; enabled: win.signedIn && !members.visible; onActivated: win.startNewProject() }
    Shortcut { sequences: ["Ctrl+PgDown"]; enabled: win.tabKeys; onActivated: registry.step(1) }
    Shortcut { sequences: ["Ctrl+PgUp"]; enabled: win.tabKeys; onActivated: registry.step(-1) }
    Instantiator {
        model: 9
        delegate: Shortcut { required property int index; sequences: ["Ctrl+" + (index + 1)]; enabled: win.tabKeys
                             onActivated: registry.pickAt(index) }
    }

    // The tab pages live here and are lent to whichever layout is up, so a page keeps its state when the window
    // turns narrow. Each one is loaded the first time its tab is shown.
    FocusScope {
        id: pageHost
        parent: win.narrow ? (phone.item ? phone.item.pageSlot : null) : (desktop.item ? desktop.item.pageSlot : null)
        anchors.fill: parent
        Repeater {
            // nothing is loaded without a person: a page's engine holds that person's data
            model: win.signedIn ? registry.tabs.filter(t => t.id !== "board") : []
            delegate: Loader {
                id: page
                required property var modelData
                readonly property bool current: registry.currentId === modelData.id && projectContext.projectId !== ""
                // really on screen: a phone's Search covers the page without changing the tab
                readonly property bool onScreen: current && win.signedIn
                                                 && (!win.narrow || (phone.item !== null && phone.item.pageShown))
                anchors.fill: parent
                visible: current
                focus: current
                function load() {
                    if (current && String(source) === "")
                        setSource(modelData.page, {context: projectContext, board: board, narrow: win.narrow, mid: win.mid,
                                                   active: page.onScreen, startupArgs: projectContext.startupArgs})
                }
                onCurrentChanged: load()
                Component.onCompleted: load()
                onLoaded: {
                    item.narrow = Qt.binding(() => win.narrow)
                    item.mid = Qt.binding(() => win.mid)
                    item.active = Qt.binding(() => page.onScreen)
                    item.startupArgs = Qt.binding(() => projectContext.startupArgs)
                    // a page may ask for another tab (an overview tile, say)
                    if (item.tabRequested) item.tabRequested.connect((id) => registry.pick(id))
                }
            }
        }
    }

    SignInForm { anchors.fill: parent; visible: !win.signedIn; appName: qsTr("Projects") }

    Loader {
        id: desktop
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        active: win.signedIn && !win.narrow
        visible: active
        sourceComponent: DesktopLayout { engine: board; registry: win.tabRegistry; mid: win.mid; onMembersRequested: members.open()
                                       onNewProjectRequested: win.startNewProject() }
    }
    Loader {
        id: phone
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        active: win.signedIn && win.narrow
        visible: active
        sourceComponent: PhoneLayout { engine: board; registry: win.tabRegistry; onMembersRequested: members.open()
                                      onNewProjectRequested: win.startNewProject() }
    }

    NewProject {
        id: newProject
        parent: C.Overlay.overlay
        sheet: win.narrow
        onCreated: (project) => {
            board.adoptProject(project)
            if (phone.item) phone.item.showProject()
            if (desktop.item) desktop.item.cursorId = ""
            announcer.text = qsTr("Project %1 created").arg(project.name)
        }
        onClosed: Qt.callLater(win.focusContent)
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
