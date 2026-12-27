// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Dock

// Quick settings glass panel opened from the dock's status island (radius 28,
// blurred via GlassRegion on objectName "glassPanel"). Primary 2x2 tiles for
// Wi-Fi, Ethernet, Bluetooth and Sound, full-width volume slider, quick actions,
// and second-level drill-down pages backed by the shared taosbar_core singletons.
FocusScope {
    id: root
    property real anchorX: 0
    property real anchorY: 0
    property string edge: "bottom"
    property real clearance: 34
    property string subpage: ""   // "", "wifi", "ethernet", "bluetooth", "sound"
    readonly property string fontFamily: Theme.fontStack
    readonly property bool dark: Theme.variant !== "light"
    readonly property bool blurred: Theme.compositorBlur && Theme.dockSurface === "translucent"

    focus: true
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Quick settings")
    Keys.onEscapePressed: {
        if (root.subpage !== "") root.subpage = "";
        else Dock.closeMenu();
    }
    Component.onCompleted: {
        forceActiveFocus();
        Wifi.setActive(true);
        Bluetooth.setActive(true);
        Audio.setMenuOpen(true);
    }
    Component.onDestruction: {
        Wifi.setActive(false);
        Bluetooth.setActive(false);
        Audio.setMenuOpen(false);
    }

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: Dock.closeMenu()
        Accessible.ignored: true
    }

    Item {
        id: panel
        objectName: "glassPanel"
        property real radius: Math.round(28 * Theme.radiusScale)
        width: 340
        height: Math.min(root.height - 24, contentCol.implicitHeight + 28)
        x: Math.max(12, Math.min(root.width - width - 12, root.anchorX - width / 2))
        y: root.edge === "top"
            ? Math.min(root.height - height - 12, root.anchorY + root.clearance)
            : Math.max(12, root.anchorY - root.clearance - height)

        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }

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
                var ctx = getContext("2d");
                ctx.clearRect(0, 0, width, height);
                if (width <= 1 || height <= 1) return;
                var x = 0.5, y = 0.5, w = width - 1, h = height - 1;
                var r = Math.max(0, Math.min(panel.radius, Math.min(w, h) / 2));
                ctx.beginPath();
                ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.arcTo(x + w, y, x + w, y + r, r);
                ctx.lineTo(x + w, y + h - r); ctx.arcTo(x + w, y + h, x + w - r, y + h, r);
                ctx.lineTo(x + r, y + h); ctx.arcTo(x, y + h, x, y + h - r, r);
                ctx.lineTo(x, y + r); ctx.arcTo(x, y, x + r, y, r);
                ctx.closePath();
                var grad = ctx.createLinearGradient(0, 0, 0, height);
                grad.addColorStop(0.0, topC);
                grad.addColorStop(1.0, botC);
                ctx.lineWidth = 1;
                ctx.strokeStyle = grad;
                ctx.stroke();
            }
        }

        Column {
            id: contentCol
            x: 14; y: 14
            width: panel.width - 28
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
                        width: (parent.width - 8) / 2
                        title: qsTr("Wi-Fi")
                        subtitle: !Wifi.available ? qsTr("Unavailable")
                                : Wifi.wifiEnabled ? (Wifi.activeSsid.length > 0 ? Wifi.activeSsid : qsTr("On")) : qsTr("Off")
                        active: Wifi.wifiEnabled
                        enabled: Wifi.switchVisible
                        onToggled: Wifi.setWifiEnabled(!Wifi.wifiEnabled)
                        onOpened: root.subpage = "wifi"
                    }
                    QsTile {
                        width: (parent.width - 8) / 2
                        title: qsTr("Ethernet")
                        readonly property bool hasEthToggle: typeof Wifi.setEthernetEnabled === "function"
                        readonly property bool ethUnmanaged: hasEthToggle && Boolean(Wifi.ethernetUnmanaged)
                        readonly property bool ethOn: hasEthToggle ? Boolean(Wifi.ethernetEnabled) : Network.ethernetPresent
                        subtitle: ethUnmanaged ? qsTr("Unmanaged")
                                : Network.ethernetText.length > 0 ? Network.ethernetText
                                : (ethOn ? qsTr("Connected") : qsTr("Off"))
                        active: ethOn
                        enabled: hasEthToggle ? Boolean(Wifi.ethernetSwitchEnabled) : Network.ethernetPresent
                        onToggled: if (hasEthToggle) Wifi.setEthernetEnabled(!ethOn)
                        onOpened: root.subpage = "ethernet"
                    }
                    QsTile {
                        width: (parent.width - 8) / 2
                        title: qsTr("Bluetooth")
                        subtitle: !Bluetooth.available ? qsTr("Unavailable") : (Bluetooth.powered ? qsTr("On") : qsTr("Off"))
                        active: Bluetooth.powered
                        enabled: Bluetooth.available
                        onToggled: Bluetooth.setPowered(!Bluetooth.powered)
                        onOpened: root.subpage = "bluetooth"
                    }
                    QsTile {
                        width: (parent.width - 8) / 2
                        title: qsTr("Sound")
                        subtitle: !Audio.hasOutput ? qsTr("No output") : (Audio.muted ? qsTr("Muted") : (Audio.percent + "%"))
                        active: Audio.hasOutput && !Audio.muted
                        enabled: Audio.hasOutput
                        onToggled: Audio.toggleMute()
                        onOpened: root.subpage = "sound"
                    }
                }

                // ---- Volume pill slider ----
                Rectangle {
                    width: parent.width
                    height: 36
                    radius: 18
                    color: Theme.track
                    border.width: 1
                    border.color: Theme.hairline

                    Rectangle {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: Math.max(36, parent.width * Math.min(1, Math.max(0, Audio.percent / 100)))
                        radius: 18
                        color: Audio.muted ? Theme.raised : Theme.accent
                    }
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: 14
                        anchors.verticalCenter: parent.verticalCenter
                        text: qsTr("Volume")
                        color: Audio.muted ? Theme.textSecondary : Theme.accentText
                        font.family: root.fontFamily; font.pixelSize: 12; font.weight: Font.DemiBold
                    }
                    Text {
                        anchors.right: parent.right; anchors.rightMargin: 14
                        anchors.verticalCenter: parent.verticalCenter
                        text: Audio.muted ? qsTr("Muted") : (Audio.percent + "%")
                        color: Theme.text
                        font.family: root.fontFamily; font.pixelSize: 12; font.weight: Font.Medium
                        font.features: { "tnum": 1 }
                    }
                    MouseArea {
                        anchors.fill: parent
                        function setFromX(mx) {
                            var pct = Math.round(Math.max(0, Math.min(1, mx / width)) * 100);
                            Audio.setPercent(pct);
                        }
                        onPressed: (e) => setFromX(e.x)
                        onPositionChanged: (e) => { if (pressed) setFromX(e.x); }
                    }
                }

                // ---- Quick actions ----
                Row {
                    width: parent.width
                    spacing: 8

                    QsAction {
                        width: (parent.width - 24) / 4
                        label: root.dark ? qsTr("Light") : qsTr("Dark")
                        onClicked: Themes.setMode(root.dark ? "light" : "dark")
                    }
                    QsAction {
                        width: (parent.width - 24) / 4
                        label: qsTr("Shot")
                        onClicked: { Dock.closeMenu(); Dock.runCommand("spectacle", []); }
                    }
                    QsAction {
                        width: (parent.width - 24) / 4
                        label: qsTr("Lock")
                        onClicked: { Dock.closeMenu(); Dock.runCommand("loginctl", ["lock-session"]); }
                    }
                    QsAction {
                        width: (parent.width - 24) / 4
                        label: qsTr("Settings")
                        onClicked: { Dock.closeMenu(); Dock.runCommand("taos-settings", []); }
                    }
                }
            }

            // ---- Second-level subpage ----
            Column {
                visible: root.subpage !== ""
                width: parent.width
                spacing: 8

                Row {
                    width: parent.width
                    spacing: 8
                    Rectangle {
                        width: 28; height: 28; radius: 14
                        color: backMa.containsMouse ? Theme.hover : Theme.raised
                        Text { anchors.centerIn: parent; text: "<"; color: Theme.text; font.family: root.fontFamily; font.pixelSize: 13; font.weight: Font.Bold }
                        MouseArea { id: backMa; anchors.fill: parent; hoverEnabled: true; onClicked: root.subpage = "" }
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.subpage === "wifi" ? qsTr("Wi-Fi")
                            : root.subpage === "ethernet" ? qsTr("Ethernet")
                            : root.subpage === "bluetooth" ? qsTr("Bluetooth")
                            : qsTr("Sound")
                        color: Theme.text
                        font.family: root.fontFamily; font.pixelSize: 14; font.weight: Font.DemiBold
                    }
                }

                // Wi-Fi subpage
                Column {
                    visible: root.subpage === "wifi"
                    width: parent.width
                    spacing: 4
                    Text {
                        visible: Wifi.wifiMessage.length > 0
                        width: parent.width; wrapMode: Text.WordWrap
                        text: Wifi.wifiMessage; color: Theme.textSecondary
                        font.family: root.fontFamily; font.pixelSize: 12
                    }
                    Repeater {
                        model: root.subpage === "wifi" ? Wifi.networks : null
                        delegate: Rectangle {
                            required property string ssid
                            required property bool active
                            required property string description
                            width: contentCol.width; height: 34; radius: 10
                            color: active ? Theme.selection : (wMa.containsMouse ? Theme.hover : "transparent")
                            Text {
                                anchors.left: parent.left; anchors.leftMargin: 10
                                anchors.right: parent.right; anchors.rightMargin: 10
                                anchors.verticalCenter: parent.verticalCenter
                                text: ssid; elide: Text.ElideRight
                                color: Theme.text; font.family: root.fontFamily; font.pixelSize: 12
                                font.weight: active ? Font.DemiBold : Font.Normal
                            }
                            MouseArea { id: wMa; anchors.fill: parent; hoverEnabled: true; onClicked: Wifi.connectTo(ssid) }
                        }
                    }
                }

                // Ethernet subpage (surfaces #5136 NmClient takeover/confirm when available)
                Column {
                    visible: root.subpage === "ethernet"
                    width: parent.width
                    spacing: 6
                    readonly property bool hasEthCtrl: typeof Wifi.takeOverEthernet === "function"
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        text: (parent.hasEthCtrl && Wifi.ethernetMessage && Wifi.ethernetMessage.length > 0)
                            ? Wifi.ethernetMessage
                            : (Network.ethernetText.length > 0 ? Network.ethernetText : qsTr("No cable detected"))
                        color: Theme.textSecondary; font.family: root.fontFamily; font.pixelSize: 12
                    }
                    Rectangle {
                        visible: parent.hasEthCtrl && Boolean(Wifi.ethernetUnmanaged)
                        width: parent.width; height: 32; radius: 10
                        color: ethTakeMa.containsMouse ? Theme.hover : Theme.raised
                        Text {
                            anchors.centerIn: parent
                            text: (parent.parent.hasEthCtrl && Wifi.ethernetTakingOver) ? qsTr("Asking for permission") : qsTr("Let taOS manage it")
                            color: Theme.text; font.family: root.fontFamily; font.pixelSize: 12; font.weight: Font.Medium
                        }
                        MouseArea {
                            id: ethTakeMa; anchors.fill: parent; hoverEnabled: true
                            enabled: !(parent.parent.hasEthCtrl && Wifi.ethernetTakingOver)
                            onClicked: if (parent.parent.hasEthCtrl) Wifi.takeOverEthernet()
                        }
                    }
                    Text {
                        visible: parent.hasEthCtrl && Boolean(Wifi.ethernetConfirmPending)
                        width: parent.width; wrapMode: Text.WordWrap
                        text: parent.hasEthCtrl ? (Wifi.ethernetConfirmText || "") : ""; color: Theme.text
                        font.family: root.fontFamily; font.pixelSize: 12
                    }
                    Row {
                        visible: parent.hasEthCtrl && Boolean(Wifi.ethernetConfirmPending)
                        spacing: 8
                        QsAction { width: 100; label: qsTr("Cancel"); onClicked: if (parent.parent.hasEthCtrl) Wifi.cancelEthernetOff() }
                        QsAction { width: 100; label: qsTr("Turn off"); onClicked: if (parent.parent.hasEthCtrl) Wifi.confirmEthernetOff() }
                    }
                }

                // Bluetooth subpage
                Column {
                    visible: root.subpage === "bluetooth"
                    width: parent.width
                    spacing: 4
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        text: Bluetooth.available ? (Bluetooth.powered ? qsTr("Bluetooth is on") : qsTr("Bluetooth is off")) : qsTr("No Bluetooth adapter")
                        color: Theme.textSecondary; font.family: root.fontFamily; font.pixelSize: 12
                    }
                }

                // Sound subpage
                Column {
                    visible: root.subpage === "sound"
                    width: parent.width
                    spacing: 4
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        text: Audio.description
                        color: Theme.textSecondary; font.family: root.fontFamily; font.pixelSize: 12
                    }
                }
            }
        }
    }

    component QsTile: Rectangle {
        id: tile
        property string title: ""
        property string subtitle: ""
        property bool active: false
        signal toggled()
        signal opened()
        height: 54
        radius: 16
        color: active ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.22) : Theme.raised
        border.width: 1
        border.color: active ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.45) : Theme.hairline

        MouseArea {
            anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
            width: parent.width - 28
            onClicked: tile.toggled()
        }
        Column {
            anchors.left: parent.left; anchors.leftMargin: 12
            anchors.right: parent.right; anchors.rightMargin: 28
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1
            Text {
                width: parent.width; elide: Text.ElideRight
                text: tile.title; color: Theme.text
                font.family: root.fontFamily; font.pixelSize: 12; font.weight: Font.DemiBold
            }
            Text {
                width: parent.width; elide: Text.ElideRight
                text: tile.subtitle; color: Theme.textSecondary
                font.family: root.fontFamily; font.pixelSize: 11
            }
        }
        Item {
            anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom
            width: 28
            Text { anchors.centerIn: parent; text: ">"; color: Theme.textSecondary; font.family: root.fontFamily; font.pixelSize: 12 }
            MouseArea { anchors.fill: parent; onClicked: tile.opened() }
        }
    }

    component QsAction: Rectangle {
        id: act
        property string label: ""
        signal clicked()
        height: 36
        radius: 12
        color: actMa.containsMouse ? Theme.hover : Theme.raised
        border.width: 1
        border.color: Theme.hairline
        Text {
            anchors.centerIn: parent
            text: act.label; color: Theme.text
            font.family: root.fontFamily; font.pixelSize: 11; font.weight: Font.Medium
        }
        MouseArea { id: actMa; anchors.fill: parent; hoverEnabled: true; onClicked: act.clicked() }
    }
}
