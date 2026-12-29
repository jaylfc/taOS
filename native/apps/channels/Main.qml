// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Channels: how agents are reached from other apps. The window shows the engine's
// rows and calls its changes. Deep links, for people and agents alike:
//   --item <id>                            open one
//   --page new|new:<kind>|edit|remove      a sheet (edit and remove need --item)
TaosWindow {
    id: win
    objectName: "channelsWindow"
    width: 1240
    height: 800
    minimumWidth: 360
    minimumHeight: 440
    title: qsTr("Channels")

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    property int pendingItem: 0
    property string pendingPage: ""
    property bool wasCompact: false
    property int autoPicked: 0 // the page the window opened by itself, not the person

    ChannelsEngine {
        id: eng
        objectName: "channels"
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
        pendingItem = parseInt(arg(args, "--item")) || 0
        pendingPage = arg(args, "--page")
        choose()
    }
    function choose() {
        if (!eng.loaded)
            return
        if (pendingItem !== 0) {
            eng.select(pendingItem)
            pendingItem = 0
        }
        // the width itself: in onWidthChanged a property may not have followed yet
        if (!Look.isCompact(width) && eng.selected === 0 && eng.groups.length > 0 && eng.query === "")
            eng.select(autoPicked = eng.groups[0].rows[0].id)
        if (pendingPage !== "" && eng.formReady) {
            const what = pendingPage
            pendingPage = ""
            openPage(what)
        }
    }
    function openPage(what) {
        if (!eng.loaded)
            return
        if (what === "new")
            add.start("")
        else if (what.indexOf("new:") === 0 && eng.formReady)
            add.start(what.substring(4))
        else if (eng.current.id !== undefined) {
            if (what === "edit")
                editor.start(eng.current)
            else if (what === "remove")
                removal.ask(eng.current)
        }
    }

    // a sheet can hold a token somebody typed: it does not outlive the sign-in or the window
    function closeSheets() {
        add.close()
        editor.close()
        removal.close()
    }
    onSignedInChanged: if (!signedIn) closeSheets()
    onClosing: closeSheets()

    Connections {
        target: eng
        function onChanged() { win.choose() }
    }
    onWidthChanged: {
        const narrow = Look.isCompact(width)
        if (narrow && !wasCompact && pendingItem === 0 && eng.selected === autoPicked)
            eng.select(0)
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
    Shortcut { sequence: "Ctrl+N"; enabled: win.signedIn && eng.loaded; onActivated: add.start("") }

    SignInForm {
        objectName: "signIn"
        anchors.fill: parent
        visible: !win.signedIn
        appName: qsTr("Channels")
    }

    ListDetail {
        anchors.fill: parent
        visible: win.signedIn
        detailOpen: eng.selected !== 0
        detailTitle: eng.current.kind || ""
        onBackRequested: eng.select(0)
        list: Component {
            ChannelList { engine: eng; onAddAsked: add.start("") }
        }
        detail: Component {
            ChannelPage {
                engine: eng
                onAddAsked: add.start("")
                onEditAsked: editor.start(eng.current)
                onRemoveAsked: removal.ask(eng.current)
            }
        }
    }

    AddSheet { id: add; engine: eng }
    FormSheet {
        id: editor
        objectName: "editSheet"
        property int channel: 0
        title: qsTr("Edit channel")
        busy: eng.busy === "save"
        // the agent's display name can arrive after the sheet is open
        function name() {
            const r = eng.row(channel)
            if (r.kind)
                heading.text = qsTr("Edit %1 for %2").arg(r.kind).arg(r.agent)
        }
        function start(row) {
            eng.clearMessages()
            channel = row.id
            name()
            editForm.load(row.type, row.id)
            open()
        }
        onClosed: editForm.clear()
        TaosText {
            id: heading
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            font.pixelSize: Look.heading
            font.weight: Font.Bold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        ChannelForm {
            id: editForm
            engine: eng
            submitText: qsTr("Save changes")
            onCancelled: editor.close()
            onSubmitted: (values, tokens) => eng.save(editor.channel, values, tokens)
        }
        Connections {
            target: eng
            function onDone(op, ok) { if (ok && op === "save") editor.close() }
            function onChanged() { if (editor.visible) editor.name() }
        }
    }
    ConfirmSheet {
        id: removal
        objectName: "removeSheet"
        property int channel: 0
        destructive: true
        confirmText: qsTr("Remove")
        busy: eng.busy === "remove"
        detail: qsTr("The agent is no longer set up for it. A saved token stays in Secrets.")
        function name() {
            const r = eng.row(channel)
            if (r.kind)
                title = qsTr("Remove %1 for %2?").arg(r.kind).arg(r.agent)
        }
        function ask(row) {
            eng.clearMessages()
            errorText = ""
            channel = row.id
            name()
            open()
        }
        onAccepted: eng.remove(channel)
        Connections {
            target: eng
            function onChanged() { if (removal.visible) removal.name() }
            function onDone(op, ok) {
                if (op !== "remove" || !removal.visible)
                    return
                if (ok)
                    removal.close()
                else
                    removal.errorText = eng.actionError
            }
        }
    }
}
