// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Models: unified Models + Providers + Offline model app on the native desktop.
// Pages:
//   computers  "On your computers" (downloaded models, catalogue/installer, local & worker engines)
//   cloud      "Cloud services"    (online providers, keys, models, used-by agents)
//   offline    "Offline model"     (on-device model toggle, licence gate, download progress)
// Deep links (also used by my.taos.providers and taos-providers):
//   --page computers|cloud|offline
//   --provider <name>
//   --sheet add|key|address|remove|form:<type>
TaosWindow {
    id: win
    objectName: "modelsWindow"
    width: 1240
    height: 800
    minimumWidth: 360
    minimumHeight: 440
    title: qsTr("Models")

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool compact: Look.isCompact(width)
    property string activePage: "computers"
    property string pendingProvider: ""
    property string pendingSheet: ""
    property bool wasCompact: false
    property string autoPicked: ""

    ModelsCatalogEngine {
        id: catalog
        objectName: "modelsCatalog"
        session: Taos.session
        running: win.signedIn && win.visible
        windowActive: win.active
    }

    ProvidersEngine {
        id: eng
        objectName: "providers"
        session: Taos.session
        running: win.signedIn && win.visible
        windowActive: win.active
    }

    OfflineModelEngine {
        id: offline
        objectName: "offlineModel"
        session: Taos.session
        running: win.signedIn && win.visible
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
        const pg = arg(args, "--page")
        const prov = arg(args, "--provider")
        const sh = arg(args, "--sheet")
        if (pg === "computers" || pg === "cloud" || pg === "offline")
            activePage = pg
        else if (prov !== "" || sh !== "")
            activePage = "cloud"
        pendingProvider = prov
        pendingSheet = sh
        choose()
    }
    function choose() {
        if (!eng.loaded)
            return
        if (pendingProvider !== "") {
            eng.select(pendingProvider)
            pendingProvider = ""
        }
        if (activePage === "cloud" && !Look.isCompact(width) && eng.selected === ""
            && eng.cloudGroups.length > 0 && eng.query === "")
            eng.select(autoPicked = eng.cloudGroups[0].rows[0].name)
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
            else if (what === "key" || what === "address" || what === "priority")
                edit.ask(what, eng.current)
        }
    }
    function refreshActive() {
        if (activePage === "computers") {
            catalog.refresh()
            eng.refresh()
        } else if (activePage === "cloud") {
            eng.refresh()
        } else {
            offline.refresh()
        }
    }

    Connections {
        target: eng
        function onChanged() { win.choose() }
    }
    onActivePageChanged: {
        if (activePage === "cloud")
            choose()
    }
    onWidthChanged: {
        const narrow = Look.isCompact(width)
        if (narrow && !wasCompact && pendingProvider === "" && eng.selected === autoPicked
            && !edit.visible && !removal.visible)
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

    Shortcut { sequences: ["Ctrl+R", "F5"]; enabled: win.signedIn; onActivated: win.refreshActive() }
    Shortcut {
        sequence: "Escape"
        enabled: Look.isCompact(win.width) && eng.selected !== "" && !add.visible && !edit.visible && !removal.visible
        onActivated: eng.select("")
    }
    Shortcut { sequence: "Ctrl+N"; enabled: win.signedIn && eng.admin; onActivated: add.start("") }

    SignInForm {
        objectName: "signIn"
        anchors.fill: parent
        visible: !win.signedIn
        appName: qsTr("Models")
    }

    ColumnLayout {
        anchors.fill: parent
        visible: win.signedIn
        spacing: 0

        // Top page switcher bar
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: win.compact ? 48 : 52
            color: Look.surface
            Rectangle {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: 1
                color: Look.hairline
            }
            RowLayout {
                anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space3 }
                spacing: 8
                Item { Layout.fillWidth: true; visible: !win.compact }
                Segmented {
                    id: pageTabs
                    objectName: "pageTabs"
                    Layout.fillWidth: win.compact
                    accessibleName: qsTr("Models pages")
                    currentId: win.activePage
                    model: [
                        { id: "computers", text: win.compact ? qsTr("Computers") : qsTr("On your computers"), glyph: "cpu" },
                        { id: "cloud", text: win.compact ? qsTr("Cloud") : qsTr("Cloud services"), glyph: "plug" },
                        { id: "offline", text: win.compact ? qsTr("Offline") : qsTr("Offline model"), glyph: "download" }
                    ]
                    onActivated: function(id) { win.activePage = id }
                }
                Item { Layout.fillWidth: true; visible: !win.compact }
            }
        }

        // Page content stack
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Page 1: On your computers (with optional detail overlay for a local/worker engine)
            Item {
                anchors.fill: parent
                visible: win.activePage === "computers"
                ComputersPage {
                    anchors.fill: parent
                    visible: eng.selected === "" || eng.current.group === 0
                    catalog: catalog
                    providers: eng
                    onAddEngineAsked: add.start("")
                    onOpenEngine: function(name) { eng.select(name) }
                }
                ColumnLayout {
                    anchors.fill: parent
                    visible: eng.selected !== "" && eng.current.group !== undefined && eng.current.group !== 0
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 44
                        color: Look.surface
                        RowLayout {
                            anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space3 }
                            PillButton {
                                objectName: "backToComputers"
                                glyph: "chevron-left"
                                text: qsTr("On your computers")
                                onClicked: eng.select("")
                            }
                            Item { Layout.fillWidth: true }
                        }
                    }
                    ProviderPage {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        engine: eng
                        onKeyAsked: edit.ask("key", eng.current)
                        onAddressAsked: edit.ask("address", eng.current)
                        onPriorityAsked: edit.ask("priority", eng.current)
                        onRemoveAsked: removal.ask(eng.current)
                    }
                }
            }

            // Page 2: Cloud services
            ListDetail {
                anchors.fill: parent
                visible: win.activePage === "cloud"
                detailOpen: eng.selected !== ""
                detailTitle: eng.current.title || ""
                onBackRequested: eng.select("")
                list: Component {
                    ProviderList {
                        engine: eng
                        groupsModel: eng.cloudGroups
                        listTitle: qsTr("Cloud services")
                        onAddAsked: add.start("")
                    }
                }
                detail: Component {
                    ProviderPage {
                        engine: eng
                        onKeyAsked: edit.ask("key", eng.current)
                        onAddressAsked: edit.ask("address", eng.current)
                        onPriorityAsked: edit.ask("priority", eng.current)
                        onRemoveAsked: removal.ask(eng.current)
                    }
                }
            }

            // Page 3: Offline model
            OfflineModelPage {
                anchors.fill: parent
                visible: win.activePage === "offline"
                engine: offline
            }
        }
    }

    AddSheet { id: add; engine: eng }
    EditSheet { id: edit; engine: eng }
    RemoveSheet { id: removal; engine: eng }
}
