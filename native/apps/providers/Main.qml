// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Providers: the AI services and programs agents get their models from. The window
// shows the engine's rows and calls its changes; a signed-in desktop uses the shared
// session. Deep links, for people and agents alike:
//   --provider <name>            open one
//   --sheet add|key|address|remove|form:<type>
TaosWindow {
    id: win
    objectName: "providersWindow"
    width: 1240
    height: 800
    minimumWidth: 360
    minimumHeight: 440
    title: qsTr("Providers")

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool compact: Look.isCompact(width)
    property string pendingProvider: ""
    property string pendingSheet: ""
    property bool wasCompact: false
    property string autoPicked: "" // the page the window opened by itself, not the person

    ProvidersEngine {
        id: eng
        objectName: "providers"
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
        pendingProvider = arg(args, "--provider")
        pendingSheet = arg(args, "--sheet")
        choose()
    }
    function choose() {
        if (!eng.loaded)
            return
        if (pendingProvider !== "") {
            eng.select(pendingProvider)
            pendingProvider = ""
        }
        // the width itself, not `compact`: in onWidthChanged the property may not have followed yet
        if (!Look.isCompact(width) && eng.selected === "" && eng.groups.length > 0 && eng.query === "")
            eng.select(autoPicked = eng.groups[0].rows[0].name)
        if (pendingSheet !== "") {
            const what = pendingSheet
            pendingSheet = ""
            openSheet(what)
        }
    }
    function openSheet(what) {
        if (!eng.admin)
            return
        if (what === "add")
            add.start("")
        else if (what.indexOf("form:") === 0)
            add.start(what.substring(5))
        else if (eng.current.editable === true) {
            if (what === "remove")
                removal.ask(eng.current)
            else if (what === "key" || what === "address")
                edit.ask(what, eng.current)
        }
    }

    Connections {
        target: eng
        function onChanged() { win.choose() }
    }
    onWidthChanged: {
        // a window that becomes narrow goes back to the list, unless the person opened the page
        const narrow = Look.isCompact(width)
        if (narrow && !wasCompact && pendingProvider === "" && eng.selected === autoPicked)
            eng.select("")
        wasCompact = narrow
        choose()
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

    Shortcut { sequences: ["Ctrl+R", "F5"]; enabled: win.signedIn; onActivated: eng.refresh() }
    Shortcut { // back to the list on a narrow window; a sheet that is up answers Escape itself
        sequence: "Escape"
        enabled: Look.isCompact(win.width) && eng.selected !== "" && !add.visible && !edit.visible && !removal.visible
        onActivated: eng.select("")
    }
    Shortcut { sequence: "Ctrl+N"; enabled: win.signedIn && eng.admin; onActivated: add.start("") }

    SignInForm {
        objectName: "signIn"
        anchors.fill: parent
        visible: !win.signedIn
        appName: qsTr("Providers")
    }

    ListDetail {
        anchors.fill: parent
        visible: win.signedIn
        detailOpen: eng.selected !== ""
        detailTitle: eng.current.title || ""
        onBackRequested: eng.select("")
        list: Component {
            ProviderList { engine: eng; onAddAsked: add.start("") }
        }
        detail: Component {
            ProviderPage {
                engine: eng
                onKeyAsked: edit.ask("key", eng.current)
                onAddressAsked: edit.ask("address", eng.current)
                onRemoveAsked: removal.ask(eng.current)
            }
        }
    }

    AddSheet { id: add; engine: eng }
    EditSheet { id: edit; engine: eng }
    RemoveSheet { id: removal; engine: eng }
}
