// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Routines: what the controller does on a schedule. The window shows the engine's
// rows and calls its changes. Deep links, for people and agents alike:
//   --item <id>                            open one
//   --page new|preset:<id>|edit|delete     a sheet (edit and delete need --item)
TaosWindow {
    id: win
    objectName: "routinesWindow"
    width: 1240
    height: 800
    minimumWidth: 360
    minimumHeight: 440
    title: qsTr("Routines")

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    property int pendingItem: 0
    property string pendingPage: ""
    property bool wasCompact: false
    property int autoPicked: 0 // the page the window opened by itself, not the person

    RoutinesEngine {
        id: eng
        objectName: "routines"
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
        if (pendingPage !== "") {
            const what = pendingPage
            pendingPage = ""
            openPage(what)
        }
    }
    function openPage(what) {
        if (!eng.loaded)
            return
        if (what === "new")
            add.start(0)
        else if (what.indexOf("preset:") === 0)
            add.start(parseInt(what.substring(7)) || 0)
        else if (eng.current.id !== undefined) {
            if (what === "edit")
                editor.start(eng.current)
            else if (what === "delete")
                removal.ask(eng.current)
        }
    }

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
    Shortcut { sequence: "Ctrl+N"; enabled: win.signedIn && eng.loaded; onActivated: add.start(0) }

    SignInForm {
        objectName: "signIn"
        anchors.fill: parent
        visible: !win.signedIn
        appName: qsTr("Routines")
    }

    Rectangle {
        anchors.fill: parent
        visible: win.signedIn && eng.forbidden
        color: Look.ground
        EmptyState {
            objectName: "forbidden"
            anchors.centerIn: parent
            width: Math.min(parent.width - 2 * Look.space5, 360)
            glyph: "lock"
            title: qsTr("Only an administrator can see routines")
            detail: qsTr("The controller keeps them for administrators. Ask one to add or change a routine.")
        }
    }

    ListDetail {
        anchors.fill: parent
        visible: win.signedIn && !eng.forbidden
        detailOpen: eng.selected !== 0
        detailTitle: eng.current.name || ""
        onBackRequested: eng.select(0)
        list: Component {
            RoutineList { engine: eng; onAddAsked: add.start(0) }
        }
        detail: Component {
            RoutinePage {
                engine: eng
                onEditAsked: editor.start(eng.current)
                onRemoveAsked: removal.ask(eng.current)
            }
        }
    }

    NewSheet { id: add; engine: eng }
    FormSheet {
        id: editor
        objectName: "editSheet"
        property int routine: 0
        title: qsTr("Edit routine")
        busy: eng.busy === "update"
        function start(row) {
            eng.clearMessages()
            routine = row.id
            editForm.load(row)
            open()
        }
        TaosText {
            text: qsTr("Edit routine")
            font.pixelSize: Look.heading
            font.weight: Font.Bold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        RoutineForm {
            id: editForm
            engine: eng
            editing: true
            onCancelled: editor.close()
            onSubmitted: (fields) => eng.update(editor.routine, fields)
        }
        Connections {
            target: eng
            function onDone(op, ok) { if (ok && op === "update") editor.close() }
        }
    }
    ConfirmSheet {
        id: removal
        objectName: "removeSheet"
        property int routine: 0
        destructive: true
        confirmText: qsTr("Delete")
        busy: eng.busy === "remove"
        detail: qsTr("It will not come due again. This cannot be undone.")
        function ask(row) {
            eng.clearMessages()
            errorText = ""
            routine = row.id
            title = qsTr("Delete %1?").arg(row.name)
            open()
        }
        onAccepted: eng.remove(routine)
        Connections {
            target: eng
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
