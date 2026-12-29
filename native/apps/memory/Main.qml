// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Memory: what the memory service holds, the sorted sessions, how sorting works, each agent's memory and the
// service's settings. The window shows the engine's words and calls its changes. Deep links, for people and
// agents alike:
//   --page overview|sessions|how|agents|settings
//   --item <session number | agent name>     --date YYYY-MM-DD     --query <words>
//   --sheet model|service|rebuild
TaosWindow {
    id: win
    objectName: "memoryWindow"
    width: 1240
    height: 800
    minimumWidth: 360
    minimumHeight: 440
    title: qsTr("Memory")

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool compact: Look.isCompact(width)
    property bool opened: false // a phone shows the list until a page is chosen
    property var pending: ({})

    MemoryEngine {
        id: eng
        objectName: "memory"
        session: Taos.session
        running: win.signedIn && win.visible
        windowActive: win.active
    }

    function arg(args, key) {
        for (let i = 0; i < args.length; i++) {
            if (args[i] === key && i + 1 < args.length)
                return args[i + 1]
            if (args[i].indexOf(key + "=") === 0)
                return args[i].substring(key.length + 1)
        }
        return ""
    }
    function follow(args) {
        pending = { page: arg(args, "--page"), item: arg(args, "--item"), date: arg(args, "--date"),
                    query: arg(args, "--query"), sheet: arg(args, "--sheet") }
        choose()
    }
    function choose() {
        if (!signedIn || eng.overview.verdict === "loading" || pending.page === undefined)
            return
        const want = pending
        pending = ({})
        if (want.page)
            go(want.page)
        if (want.date)
            eng.showDay(want.date)
        if (want.query)
            eng.search(want.query)
        if (want.item && want.page === "sessions")
            eng.openSession(parseInt(want.item))
        if (want.item && want.page === "agents")
            eng.chooseAgent(want.item)
        if (want.sheet === "model" && eng.admin) {
            go("settings")
            modelSheet.ask()
        } else if (want.sheet === "service" && eng.admin) {
            go("settings")
            serviceSheet.ask()
        } else if (want.sheet === "rebuild" && eng.admin) {
            go("how")
            rebuildAsk.open()
        }
    }
    function go(page) {
        eng.page = page
        opened = true
    }

    Connections {
        target: eng
        function onChanged() { win.choose() }
        function onDone(op, ok) {
            if (ok && op === "model")
                modelSheet.close()
            if (ok && op === "service")
                serviceSheet.close()
        }
    }
    Component.onCompleted: follow(Taos.arguments)
    Connections {
        target: Taos
        function onActivated(args) {
            win.follow(args)
            win.raise()
            win.requestActivate()
        }
    }

    readonly property bool sheetUp: modelSheet.visible || serviceSheet.visible || rebuildAsk.visible
    Shortcut { sequences: ["Ctrl+R", "F5"]; enabled: win.signedIn; onActivated: eng.refresh() }
    Shortcut { // back on a narrow window; a sheet that is up answers Escape itself
        sequence: "Escape"
        enabled: win.compact && win.opened && !win.sheetUp
        onActivated: win.opened = false
    }
    Repeater { // Ctrl+1..5 open the pages
        model: 5
        Item {
            required property int index
            Shortcut {
                sequence: "Ctrl+" + (index + 1)
                enabled: win.signedIn && index < eng.pages.length
                onActivated: win.go(eng.pages[index].id)
            }
        }
    }

    SignInForm {
        objectName: "signIn"
        anchors.fill: parent
        visible: !win.signedIn
        appName: qsTr("Memory")
    }

    ListDetail {
        anchors.fill: parent
        visible: win.signedIn
        focus: true
        detailOpen: !win.compact || win.opened
        detailTitle: {
            for (let i = 0; i < eng.pages.length; i++)
                if (eng.pages[i].id === eng.page)
                    return eng.pages[i].title
            return ""
        }
        onBackRequested: win.opened = false
        list: Component {
            PageList { engine: eng; onChosen: (page) => win.go(page) }
        }
        detail: Component {
            Loader {
                source: ({ "overview": "OverviewPage.qml", "sessions": "SessionsPage.qml", "how": "HowPage.qml",
                           "agents": "AgentsPage.qml", "settings": "SettingsPage.qml" })[eng.page] || ""
                onLoaded: {
                    item.engine = eng
                    if (item.pageAsked)
                        item.pageAsked.connect(win.go)
                    if (item.rebuildAsked)
                        item.rebuildAsked.connect(rebuildAsk.open)
                    if (item.modelAsked)
                        item.modelAsked.connect(modelSheet.ask)
                    if (item.serviceAsked)
                        item.serviceAsked.connect(serviceSheet.ask)
                }
            }
        }
    }

    ModelSheet { id: modelSheet; engine: eng }
    ServiceSheet { id: serviceSheet; engine: eng }
    ConfirmSheet {
        id: rebuildAsk
        objectName: "rebuildSheet"
        title: qsTr("Rebuild every day?")
        detail: qsTr("Every kept day is sorted again. The session list is made anew: session titles, descriptions "
                     + "and numbers are replaced. Everything said and done stays as it is.")
        confirmText: qsTr("Rebuild")
        destructive: true
        onAccepted: {
            close()
            eng.rebuild()
        }
    }
}
