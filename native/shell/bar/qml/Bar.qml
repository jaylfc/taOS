// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Bar

// taOS status bar, version 0. Left: taOS button and the (empty, reserved)
// focused-window slot. Right: display, network, volume, battery, clock and date.
Item {
    id: root
    property int barHeight: 34
    property string barEdge: "top"          // top | bottom (layout.barEdge)
    property string outputName: ""
    // Network, sound and battery move into the dock's status island only while the floating dock is shown on this screen.
    readonly property bool statusInDock: root.outputName.length > 0 && typeof DockPresence !== "undefined" && DockPresence !== null && DockPresence.activeOutputs.indexOf(root.outputName) >= 0
    readonly property int sidePadding: Math.round((12) * Theme.spacingFactor)
    readonly property int itemSpacing: Math.round((4) * Theme.spacingFactor)

    // Filled later by the window tracker: focused app name and its group chip.
    property string focusedAppName: ""
    property string focusedGroup: ""

    implicitWidth: 1920
    implicitHeight: barHeight
    height: barHeight

    readonly property string fontFamily: Theme.fontStack
    Accessible.role: Accessible.ToolBar
    Accessible.name: qsTr("taOS status bar")

    Surface { id: surf; anchors.fill: parent; kind: Theme.barSurface; lineSide: root.barEdge === "bottom" ? "top" : "bottom" }
    Scanlines { anchors.fill: parent }
    StripBar {
        anchors.fill: parent
        visible: Theme.barStyle === "strip"
        outputName: root.outputName
        insetTop: surf.insetTop
        insetBottom: surf.insetBottom
    }

    // Left: taOS button, then the reserved slot (fixed width so nothing jumps when it fills).
    Row {
        id: leftRow
        visible: Theme.barStyle !== "strip"
        anchors.left: parent.left
        anchors.leftMargin: root.sidePadding
        anchors.top: parent.top
        anchors.topMargin: surf.insetTop
        anchors.bottom: parent.bottom
        anchors.bottomMargin: surf.insetBottom
        spacing: root.itemSpacing

        BarItem {
            id: taosButton
            objectName: "taosButton"
            interactive: true
            accessibleName: qsTr("taOS menu")
            accessibleHint: qsTr("Opens the taOS system menu")
            onActivated: MenuHost.openSystem(root.outputName, taosButton.mapToItem(null, 0, 0).x)
            Rectangle {
                width: 11
                height: 11
                radius: 5.5
                color: Theme.accent
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                id: wordmark
                text: "taOS"
                color: Theme.text
                font.family: root.fontFamily
                font.pixelSize: Theme.fontSize
                font.weight: Font.Bold
                renderType: Text.NativeRendering
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        BarItem {
            id: launcherButton
            objectName: "launcherButton"
            interactive: true
            accessibleName: qsTr("Apps")
            accessibleHint: qsTr("Opens the app launcher")
            onActivated: Launcher.launch()
            LauncherGlyph { anchors.verticalCenter: parent.verticalCenter }
        }
        Item {
            id: windowSlot
            objectName: "windowSlot"
            height: parent.height
            width: Math.max(120, Math.min(360, root.width * 0.28))
            clip: true
            Accessible.role: Accessible.StaticText
            Accessible.name: text.text
            Text {
                id: text
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                elide: Text.ElideRight
                text: root.focusedAppName
                color: Theme.text
                font.family: root.fontFamily
                font.pixelSize: Theme.fontSize
                font.weight: Font.Medium
                renderType: Text.NativeRendering
            }
            // Group chip goes here later (app-model section 10); nothing is drawn while empty.
        }
        Loader { active: Theme.clockPlace === "left"; height: parent.height; sourceComponent: clockItem }
    }

    // Right: status items, then clock and date.
    Row {
        id: rightRow
        visible: Theme.barStyle !== "strip"
        anchors.right: parent.right
        anchors.rightMargin: root.sidePadding
        anchors.top: parent.top
        anchors.topMargin: surf.insetTop
        anchors.bottom: parent.bottom
        anchors.bottomMargin: surf.insetBottom
        spacing: root.itemSpacing

        BarItem {
            id: desktopViewItem
            // Icons or the overview board on the desktop (~/.config/taos/desktop.json, key "mode").
            interactive: true
            accessibleName: DesktopView.overview ? qsTr("Desktop view: overview") : qsTr("Desktop view: icons")
            accessibleHint: qsTr("Switches the desktop between icons and the overview board. Shortcut: Meta+Alt+O")
            onActivated: DesktopView.toggle()
            DesktopViewGlyph { on: DesktopView.overview; anchors.verticalCenter: parent.verticalCenter }
        }
        BarItem {
            id: displayItem
            // Only where there is a compositor to ask: the menu is its front end.
            visible: Display.outputs.length > 0
            interactive: true
            accessibleName: qsTr("Display and appearance")
            accessibleHint: qsTr("Opens the display menu: scale, refresh rate, dark or light, and the colour theme")
            onActivated: MenuHost.openDisplay(root.outputName, displayItem.mapToItem(null, displayItem.width, 0).x)
            MonitorGlyph { anchors.verticalCenter: parent.verticalCenter }
        }
        BarItem {
            id: networkItem
            visible: !root.statusInDock
            interactive: true
            accessibleName: Network.description
            accessibleHint: qsTr("Opens the Wi-Fi, Ethernet and Bluetooth menu")
            onActivated: MenuHost.openNetwork(root.outputName, networkItem.mapToItem(null, networkItem.width, 0).x)
            NetworkIcon { kind: Network.kind; strength: Network.strength; anchors.verticalCenter: parent.verticalCenter }
        }
        BarItem {
            id: audioItem
            visible: !root.statusInDock
            // Always there, like the network icon: with no sound server it shows the "none" glyph and the menu says why.
            interactive: true
            accessibleName: Audio.description
            accessibleHint: qsTr("Opens the sound menu")
            onActivated: MenuHost.openAudio(root.outputName, audioItem.mapToItem(null, audioItem.width, 0).x)
            VolumeWheel {}
            VolumeIcon { level: Audio.level; anchors.verticalCenter: parent.verticalCenter }
            Text {
                visible: Audio.hasOutput
                text: Audio.muted ? qsTr("Muted") : Audio.percent + "%"
                color: Theme.textSecondary
                font.family: root.fontFamily
                font.pixelSize: Theme.fontSize
                font.weight: Font.Medium
                font.features: { "tnum": 1 }
                renderType: Text.NativeRendering
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        BarItem {
            visible: Battery.present && !root.statusInDock
            accessibleName: Battery.description
            BatteryIcon { percent: Battery.percent; charging: Battery.charging; anchors.verticalCenter: parent.verticalCenter }
            Text {
                text: Battery.percent + "%"
                color: Theme.textSecondary
                font.family: root.fontFamily
                font.pixelSize: Theme.fontSize
                font.weight: Font.Medium
                font.features: { "tnum": 1 }
                renderType: Text.NativeRendering
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        Loader { active: Theme.clockPlace === "right"; height: parent.height; sourceComponent: clockItem }
    }

    // The clock and date: in the right group (default), at the left after the window name, or centred.
    Component {
        id: clockItem
        BarItem {
            objectName: "clockButton"
            interactive: typeof SystemMenu !== "undefined" && SystemMenu !== null && SystemMenu.canOpenHomePanel
            accessibleName: qsTr("Date and time: %1 %2").arg(Clock.date).arg(Clock.time)
            accessibleHint: qsTr("Opens the home panel")
            onActivated: SystemMenu.openHomePanel(root.outputName)
            spacing: 8
            Text {
                text: Clock.date
                color: Theme.textSecondary
                font.family: root.fontFamily
                font.pixelSize: Theme.fontSize
                font.weight: Font.Medium
                renderType: Text.NativeRendering
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: Clock.time
                color: Theme.text
                font.family: root.fontFamily
                font.pixelSize: Theme.fontSize
                font.weight: Font.Medium
                font.features: { "tnum": 1 }
                renderType: Text.NativeRendering
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
    Loader {
        active: Theme.clockPlace === "center" && Theme.barStyle !== "strip"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: surf.insetTop
        anchors.bottom: parent.bottom
        anchors.bottomMargin: surf.insetBottom
        sourceComponent: clockItem
    }
}
