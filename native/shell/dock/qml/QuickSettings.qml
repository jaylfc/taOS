// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock
import Taos.Bar as Bar
import "qrc:/taos/bar/qml" as BarQml

// Quick settings glass panel opened above the dock's status island (radius 28,
// blurred via GlassRegion on objectName "glassPanel"). Primary 2x2 tiles for
// Wi-Fi, Ethernet, Bluetooth and Sound, accessible volume slider (bar MuteButton
// + LevelSlider), quick actions, and second-level drill-down pages embedding the
// bar's real NetMenuBody, AudioMenuBody and DisplayMenuBody inside a clipped Flickable.
FocusScope {
    id: root
    property real anchorX: 0
    property real anchorY: 0
    property string edge: "bottom"
    property real clearance: 34
    property string subpage: ""   // "", "net", "audio", "display"
    readonly property string fontFamily: Theme.fontStack
    readonly property bool dark: Theme.variant !== "light"
    readonly property bool blurred: Theme.compositorBlur && Theme.dockSurface === "translucent"

    focus: true
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Quick settings")

    function moveFocus(forward) {
        var cur = root.Window.window ? root.Window.window.activeFocusItem : null
        var n = cur ? cur.nextItemInFocusChain(forward) : null
        if (n) n.forceActiveFocus()
    }
    function syncMenuHost() {
        if (root.subpage === "net") Bar.MenuHost.setOpen(true, "network")
        else if (root.subpage === "audio") Bar.MenuHost.setOpen(true, "audio")
        else if (root.subpage === "display") Bar.MenuHost.setOpen(true, "display")
        else Bar.MenuHost.setOpen(false, "")
    }
    function handleDismiss(closeWhole) {
        if (Bar.Display.trialActive) {
            Bar.Display.revert()
            return
        }
        if (closeWhole) {
            Dock.closeMenu()
        } else {
            if (subLoader.item && typeof subLoader.item.clearSecrets === "function") subLoader.item.clearSecrets()
            root.subpage = ""
            flick.contentY = 0
        }
    }
    onSubpageChanged: syncMenuHost()
    Keys.onEscapePressed: handleDismiss(root.subpage === "")
    Keys.onDownPressed: moveFocus(true)
    Keys.onUpPressed: moveFocus(false)

    Component.onCompleted: {
        forceActiveFocus()
        Network.refresh()
        if (Bar.Display.trialActive) root.subpage = "display"
        syncMenuHost()
    }
    Component.onDestruction: {
        if (subLoader.item && typeof subLoader.item.clearSecrets === "function") subLoader.item.clearSecrets()
        Bar.MenuHost.setOpen(false, "")
    }

    Connections {
        target: Bar.MenuHost
        function onOpenRequested(kind, output, anchorRight) {
            if (kind === "network") root.subpage = "net"
            else if (kind === "audio") root.subpage = "audio"
            else if (kind === "display") root.subpage = "display"
        }
    }
    Connections {
        target: Bar.Display
        function onTrialChanged() {
            if (Bar.Display.trialActive) {
                root.subpage = "display"
                Qt.callLater(function () {
                    if (subLoader.item && typeof subLoader.item.focusConfirm === "function")
                        subLoader.item.focusConfirm()
                })
            }
        }
    }

    // Spoken announcements for screen readers across all Quick Settings backends.
    Item { id: live; width: 1; height: 1; Accessible.role: Accessible.StaticText; Accessible.name: "" }
    Connections { target: Wifi; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Bluetooth; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Audio; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Bar.Display; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Bar.Plugins; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: root.handleDismiss(true)
        Accessible.ignored: true
    }

    Item {
        id: panel
        objectName: "glassPanel"
        property real radius: Math.round(28 * Theme.radiusScale)
        width: 364
        height: Math.min(root.height - 32, contentCol.implicitHeight + 28)
        x: Math.max(12, Math.min(root.width - width - 12, root.anchorX - width / 2))
        y: root.edge === "top"
            ? Math.min(root.height - height - 12, root.anchorY + root.clearance)
            : Math.max(12, root.anchorY - root.clearance - height)

        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; Accessible.ignored: true }

        Rectangle {
            anchors.fill: parent
            radius: panel.radius
            color: root.blurred ? "transparent"
                 : Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, root.dark ? 0.90 : 0.94)
            gradient: root.blurred ? qsGrad : null
            Gradient {
                id: qsGrad
                GradientStop { position: 0.0; color: Theme.glassBlurTop }
                GradientStop { position: 1.0; color: Theme.glassBlurBottom }
            }
            border.width: root.blurred ? 0 : Theme.borderWidth
            border.color: Theme.glassStroke
        }

        Canvas {
            visible: root.blurred && Theme.borderWidth > 0
            anchors.fill: parent
            antialiasing: true
            readonly property color topC: Theme.glassRimTop
            readonly property color botC: Theme.glassRimBottom
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onTopCChanged: requestPaint()
            onBotCChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)
                if (width <= 1 || height <= 1) return
                var x = 0.5, y = 0.5, w = width - 1, h = height - 1
                var r = Math.max(0, Math.min(panel.radius, Math.min(w, h) / 2))
                ctx.beginPath()
                ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.arcTo(x + w, y, x + w, y + r, r)
                ctx.lineTo(x + w, y + h - r); ctx.arcTo(x + w, y + h, x + w - r, y + h, r)
                ctx.lineTo(x + r, y + h); ctx.arcTo(x, y + h, x, y + h - r, r)
                ctx.lineTo(x, y + r); ctx.arcTo(x, y, x + r, y, r)
                ctx.closePath()
                var grad = ctx.createLinearGradient(0, 0, 0, height)
                grad.addColorStop(0.0, topC)
                grad.addColorStop(1.0, botC)
                ctx.lineWidth = 1
                ctx.strokeStyle = grad
                ctx.stroke()
            }
        }

        Flickable {
            id: flick
            anchors.fill: parent
            anchors.margins: 14
            contentWidth: width
            contentHeight: contentCol.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height

            Column {
                id: contentCol
                width: flick.width
                spacing: 10

                // ---- Main Quick Settings page ----
                Column {
                    visible: root.subpage === ""
                    width: parent.width
                    spacing: 10

                    Grid {
                        width: parent.width
                        columns: 2
                        columnSpacing: 8
                        rowSpacing: 8

                        QsTile {
                            id: wifiTile
                            width: (parent.width - 8) / 2
                            title: qsTr("Wi-Fi")
                            switchable: !Wifi.wifiExternal
                            subtitle: !Wifi.available ? qsTr("Unavailable")
                                    : Wifi.wifiExternal ? Wifi.wifiMessage
                                    : Wifi.wifiEnabled ? (Wifi.activeSsid.length > 0 ? Wifi.activeSsid : qsTr("On")) : qsTr("Off")
                            active: Wifi.wifiExternal ? Wifi.activeSsid.length > 0 : Wifi.wifiEnabled
                            enabled: Wifi.wifiExternal || (Wifi.switchVisible && Wifi.switchEnabled)
                            onToggled: Wifi.setWifiEnabled(!Wifi.wifiEnabled)
                            onOpened: root.subpage = "net"
                            icon: BarQml.NetworkIcon {
                                kind: "wifi"
                                strength: Wifi.activeStrength > 0 ? Wifi.activeStrength : 80
                                color: wifiTile.iconColor
                            }
                        }
                        QsTile {
                            id: btTile
                            width: (parent.width - 8) / 2
                            title: qsTr("Bluetooth")
                            subtitle: !Bluetooth.available ? qsTr("Unavailable") : (Bluetooth.powered ? qsTr("On") : qsTr("Off"))
                            active: Bluetooth.powered
                            enabled: Bluetooth.available
                            onToggled: Bluetooth.setPowered(!Bluetooth.powered)
                            onOpened: root.subpage = "net"
                            icon: BarQml.BluetoothGlyph {
                                color: btTile.iconColor
                            }
                        }
                    }

                    // One tile per cable port. Pressing it opens the network page; its switch is a separate target.
                    Repeater {
                        model: Wifi.ethernetPorts
                        delegate: QsTile {
                            id: ethTile
                            required property var modelData
                            width: parent.width
                            objectName: "portTile-" + modelData.iface
                            title: modelData.title
                            subtitle: modelData.text
                            active: modelData.on
                            ownSwitch: true
                            onToggled: Wifi.setPortEnabled(modelData.iface, !modelData.on)
                            onOpened: root.subpage = "net"
                            icon: BarQml.NetworkIcon {
                                kind: "wired"
                                color: ethTile.iconColor
                            }
                        }
                    }
                    // Turning off the only connection asks first.
                    Column {
                        visible: Wifi.ethernetConfirmPending
                        width: parent.width
                        spacing: 6
                        Text {
                            width: parent.width; wrapMode: Text.WordWrap
                            text: Wifi.ethernetConfirmText; color: Theme.text
                            font.family: root.fontFamily; font.pixelSize: 12; font.weight: Font.DemiBold
                            Accessible.role: Accessible.AlertMessage
                            Accessible.name: text
                        }
                        Row {
                            spacing: 8
                            BarQml.PillButton { objectName: "ethernetCancel"; text: qsTr("Cancel"); onActivated: Wifi.cancelEthernetOff() }
                            BarQml.PillButton { objectName: "ethernetConfirm"; text: qsTr("Turn off"); onActivated: Wifi.confirmEthernetOff() }
                        }
                    }
                    QsTile {
                        id: soundTile
                        width: parent.width
                        title: qsTr("Sound")
                        subtitle: !Audio.hasOutput ? qsTr("No output") : (Audio.muted ? qsTr("Muted") : (Audio.percent + "%"))
                        active: Audio.hasOutput && !Audio.muted
                        enabled: Audio.hasOutput
                        onToggled: Audio.toggleMute()
                        onOpened: root.subpage = "audio"
                        icon: BarQml.VolumeIcon {
                            level: Audio.level
                            color: soundTile.iconColor
                        }
                    }

                    // ---- Accessible volume row (reuses bar MuteButton + LevelSlider) ----
                    Rectangle {
                        width: parent.width
                        height: 40
                        radius: 20
                        color: Theme.raised
                        border.width: 1
                        border.color: Theme.hairline

                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: 8
                            anchors.rightMargin: 12
                            spacing: 8

                            BarQml.MuteButton {
                                anchors.verticalCenter: parent.verticalCenter
                                glyph: "speaker"
                                level: Audio.level
                                muted: Audio.muted
                                label: qsTr("Mute output")
                                onToggled: function (m) { Audio.setMuted(m) }
                            }
                            BarQml.LevelSlider {
                                width: parent.width - 28 - 44 - 16
                                anchors.verticalCenter: parent.verticalCenter
                                label: qsTr("Output volume")
                                value: Audio.percent
                                dimmed: Audio.muted
                                onMoved: function (v) { Audio.setPercent(v) }
                            }
                            Text {
                                width: 44
                                horizontalAlignment: Text.AlignRight
                                anchors.verticalCenter: parent.verticalCenter
                                text: Audio.muted ? qsTr("Muted") : (Audio.percent + "%")
                                color: Audio.muted ? Theme.textSecondary : Theme.text
                                font.family: root.fontFamily; font.pixelSize: 12; font.weight: Font.Medium
                                font.features: { "tnum": 1 }
                            }
                        }
                    }

                    // ---- Quick actions ----
                    Row {
                        width: parent.width
                        spacing: 6

                        QsAction {
                            width: (parent.width - 24) / 5
                            label: root.dark ? qsTr("Light") : qsTr("Dark")
                            glyphKind: root.dark ? "sun" : "moon"
                            onClicked: Themes.setMode(root.dark ? "light" : "dark")
                        }
                        QsAction {
                            width: (parent.width - 24) / 5
                            label: qsTr("Display")
                            glyphKind: "display"
                            onClicked: {
                                if (Bar.Display.outputs.length > 0) {
                                    root.subpage = "display"
                                } else {
                                    Dock.closeMenu()
                                    Dock.runCommand("taos-settings", ["--section", "display"])
                                }
                            }
                        }
                        QsAction {
                            width: (parent.width - 24) / 5
                            label: qsTr("Screenshot")
                            glyphKind: "shot"
                            onClicked: { Dock.closeMenu(); Dock.runCommand("spectacle", []) }
                        }
                        QsAction {
                            width: (parent.width - 24) / 5
                            label: qsTr("Lock")
                            glyphKind: "lock"
                            onClicked: { Dock.closeMenu(); Dock.runCommand("loginctl", ["lock-session"]) }
                        }
                        QsAction {
                            width: (parent.width - 24) / 5
                            label: qsTr("Settings")
                            glyphKind: "settings"
                            onClicked: { Dock.closeMenu(); Dock.runCommand("taos-settings", []) }
                        }
                    }
                }

                // ---- Second-level subpage (embeds real bar menu bodies) ----
                Column {
                    visible: root.subpage !== ""
                    width: parent.width
                    spacing: 8

                    Row {
                        width: parent.width
                        spacing: 8

                        Rectangle {
                            id: backBtn
                            width: 30; height: 30; radius: 15
                            color: backMa.containsMouse ? Theme.hover : Theme.raised
                            border.width: backBtn.activeFocus ? 2 : 1
                            border.color: backBtn.activeFocus ? Theme.focusRing : Theme.hairline
                            activeFocusOnTab: true
                            Accessible.role: Accessible.Button
                            Accessible.name: qsTr("Back to quick settings")
                            Accessible.focusable: true
                            Accessible.onPressAction: backBtn.goBack()
                            function goBack() { root.handleDismiss(false) }
                            Keys.onReturnPressed: goBack()
                            Keys.onEnterPressed: goBack()
                            Keys.onSpacePressed: goBack()

                            QsChevron { anchors.centerIn: parent; direction: -1; color: Theme.text }
                            MouseArea { id: backMa; anchors.fill: parent; hoverEnabled: true; onClicked: backBtn.goBack() }
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.subpage === "net" ? qsTr("Network and Bluetooth")
                                : root.subpage === "audio" ? qsTr("Sound")
                                : qsTr("Display")
                            color: Theme.text
                            font.family: root.fontFamily; font.pixelSize: 14; font.weight: Font.DemiBold
                            Accessible.role: Accessible.Heading
                            Accessible.name: text
                        }
                    }

                    Loader {
                        id: subLoader
                        objectName: "subLoader"
                        width: parent.width
                        active: root.subpage !== ""
                        source: root.subpage === "net" ? "qrc:/taos/bar/qml/NetMenuBody.qml"
                              : root.subpage === "audio" ? "qrc:/taos/bar/qml/AudioMenuBody.qml"
                              : root.subpage === "display" ? "qrc:/taos/bar/qml/DisplayMenuBody.qml"
                              : ""
                        onLoaded: {
                            if (root.subpage === "display" && Bar.Display.trialActive && item && typeof item.focusConfirm === "function")
                                Qt.callLater(function () { if (item) item.focusConfirm() })
                        }
                    }
                }
            }
        }
    }
}
