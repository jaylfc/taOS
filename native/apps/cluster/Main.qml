// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Devices: the paired devices, and a switch for each thing the controller says one of them may do.
// A signed-in desktop uses the shared session. There is no sign-in form of this app's own.
TaosWindow {
    id: win
    objectName: "clusterWindow"
    width: 1120
    height: 760
    minimumWidth: 360
    minimumHeight: 440
    title: qsTr("Cluster")

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    property string pendingDevice: ""
    property bool wasCompact: false

    ClusterDevices {
        id: dev
        objectName: "devices"
        session: Taos.session
        running: win.signedIn && win.visible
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
    function openDevice(id) {
        if (!id)
            return
        pendingDevice = id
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
        if (!Look.isCompact(win.width) && dev.selectedId === "" && dev.loaded && dev.count > 0)
            dev.select(dev.devices[0].id)
    }

    Connections {
        target: dev
        function onDevicesChanged() { win.chooseInitial() }
        function onStateChanged() { win.chooseInitial() }
    }
    onWidthChanged: {
        const compact = Look.isCompact(width)
        // A window that becomes narrow starts on the list. The detail is one step in, with a way back.
        if (compact && !wasCompact && pendingDevice === "")
            dev.select("")
        wasCompact = compact
        chooseInitial()
    }
    Component.onCompleted: openDevice(deviceArg(Taos.arguments))
    Connections {
        target: Taos
        function onActivated(args) {
            win.openDevice(win.deviceArg(args))
            win.raise()
            win.requestActivate()
        }
    }

    Shortcut { sequences: ["Ctrl+R", "F5"]; enabled: win.signedIn; onActivated: dev.refresh() }
    Shortcut {
        sequence: "Escape"
        enabled: Look.isCompact(win.width) && dev.selectedId !== ""
        onActivated: dev.select("")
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
        detailOpen: dev.selectedId !== ""
        detailTitle: dev.device(dev.selectedId).name || ""
        onBackRequested: dev.select("")
        list: Component { DeviceList { devices: dev } }
        detail: Component { DeviceDetail { devices: dev } }
    }
}
