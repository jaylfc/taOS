// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Cluster: the paired devices, and the machines of the cluster. The segmented control
// switches between the two pages; each page shows its list, and one open device or
// machine at a time. A signed-in desktop uses the shared session. There is no sign-in
// form of this app's own.
TaosWindow {
    id: win
    objectName: "clusterWindow"
    width: 1120
    height: 760
    minimumWidth: 360
    minimumHeight: 440
    title: qsTr("Cluster")

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property string argsPage: pageArg(Taos.arguments)
    property string page: (argsPage === "machines" || argsPage === "devices") ? argsPage : "devices"
    property string pendingDevice: ""
    property bool wasCompact: false

    ClusterDevices {
        id: dev
        objectName: "devices"
        session: Taos.session
        running: win.signedIn && win.visible && win.page === "devices"
        windowActive: win.active
    }
    ClusterMachines {
        id: mac
        objectName: "machines"
        session: Taos.session
        running: win.signedIn && win.visible && win.page === "machines"
        windowActive: win.active
    }

    function deviceArg(args) {
        for (let i = 0; i < args.length; i++) {
            if (args[i] === "--device" && i + 1 < args.length)
                return args[i + 1]
            if (args[i].indexOf("--device=") === 0)
                return args[i].substring(9)
        }
        return ""
    }
    function pageArg(args) {
        for (let i = 0; i < args.length; i++) {
            if (args[i] === "--page" && i + 1 < args.length)
                return args[i + 1]
            if (args[i].indexOf("--page=") === 0)
                return args[i].substring(7)
        }
        return ""
    }
    function sheetArg(args) {
        for (let i = 0; i < args.length; i++) {
            if (args[i] === "--sheet" && i + 1 < args.length)
                return args[i + 1]
            if (args[i].indexOf("--sheet=") === 0)
                return args[i].substring(8)
        }
        return ""
    }
    function applyArgs(args) {
        const sh = sheetArg(args)
        const pg = pageArg(args)
        if (sh === "add") {
            page = "machines"
            Qt.callLater(function() { addWorkerSheet.ask() })
            return
        }
        if (pg === "machines" || pg === "devices")
            page = pg
        openDevice(deviceArg(args))
    }
    function openDevice(id) {
        if (!id)
            return
        pendingDevice = id
        // Open the device on the devices page: switch there first, then select it.
        if (page !== "devices")
            page = "devices"
        chooseInitial()
    }
    function chooseInitial() {
        if (pendingDevice !== "") {
            const row = dev.device(pendingDevice)
            if (row && row.id) {
                dev.select(pendingDevice)
                pendingDevice = ""
            } else if (dev.loaded) {
                pendingDevice = ""
            } else {
                return
            }
        }
        if (!Look.isCompact(win.width)) {
            if (page === "devices" && dev.selectedId === "" && dev.loaded && dev.count > 0)
                dev.select(dev.devices[0].id)
            else if (page === "machines" && mac.selectedId === "" && mac.loaded && mac.count > 0)
                mac.select(mac.machines[0].id)
        }
    }

    Connections {
        target: dev
        function onDevicesChanged() { win.chooseInitial() }
        function onStateChanged() { win.chooseInitial() }
    }
    Connections {
        target: mac
        function onMachinesChanged() { win.chooseInitial() }
        function onStateChanged() { win.chooseInitial() }
    }
    onWidthChanged: {
        const compact = Look.isCompact(width)
        // A window that becomes narrow starts on the list. The detail is one step in, with a way back.
        if (compact && !wasCompact && pendingDevice === "") {
            if (page === "machines")
                mac.select("")
            else
                dev.select("")
        }
        wasCompact = compact
        chooseInitial()
    }
    onPageChanged: {
        // Changing the page never leaves the window on a detail of the other page.
        if (page === "machines")
            dev.select("")
        else
            mac.select("")
        chooseInitial()
    }
    Component.onCompleted: applyArgs(Taos.arguments)
    Connections {
        target: Taos
        function onActivated(args) {
            win.applyArgs(args)
            win.raise()
            win.requestActivate()
        }
    }

    Shortcut { sequences: ["Ctrl+R", "F5"]; enabled: win.signedIn; onActivated: (page === "machines" ? mac : dev).refresh() }
    Shortcut {
        sequence: "Escape"
        enabled: Look.isCompact(win.width) && (page === "machines" ? mac.selectedId : dev.selectedId) !== ""
        onActivated: (page === "machines" ? mac : dev).select("")
    }

    SignInForm {
        objectName: "signIn"
        anchors.fill: parent
        visible: !win.signedIn
        appName: qsTr("Cluster")
    }

    ListDetail {
        anchors.fill: parent
        visible: win.signedIn
        detailOpen: (win.page === "machines" ? mac.selectedId : dev.selectedId) !== ""
        detailTitle: {
            mac.machines; dev.devices // follow each refresh, as the panes do
            return win.page === "machines" ? (mac.machine(mac.selectedId).name || "")
                                           : (dev.device(dev.selectedId).name || "")
        }
        onBackRequested: (win.page === "machines" ? mac : dev).select("")
        list: win.page === "machines" ? machineList : deviceList
        detail: win.page === "machines" ? machineDetail : deviceDetail
    }

    Component {
        id: machineList
        MachineList { machines: mac; page: win.page;
                      onPageChosen: function(id) { win.page = id }
                      onAddAsked: addWorkerSheet.ask() }
    }
    Component {
        id: deviceList
        DeviceList { devices: dev; page: win.page;
                     onPageChosen: function(id) { win.page = id } }
    }
    Component {
        id: machineDetail
        MachineDetail { machines: mac }
    }
    Component {
        id: deviceDetail
        DeviceDetail { devices: dev }
    }

    AddWorkerSheet {
        id: addWorkerSheet
        machines: mac
    }
}
