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
    // Room for a camera hole and round corners, in logical px (TAOS_BAR_SAFE_AREA).
    property int safeAreaLeft: 0
    property int safeAreaTop: 0
    property int safeAreaRight: 0
    // The phone's bar holds the taOS button, network, sound, battery and clock, and always in this form: between the
    // camera hole and the round corner there is no room for more. The display is in Settings.
    property bool phoneProfile: false
    property var shade: null                // the phone's pull-down panel (PhoneShade), only from PhoneBar.qml
    readonly property bool strip: Theme.barStyle === "strip" && !phoneProfile
    readonly property string clockPlace: phoneProfile ? "right" : Theme.clockPlace
    // Network, sound and battery move into the dock's status island only while the floating dock is shown on this screen.
    readonly property bool statusInDock: root.outputName.length > 0 && typeof DockPresence !== "undefined" && DockPresence !== null && DockPresence.activeOutputs.indexOf(root.outputName) >= 0
    readonly property int sidePadding: Math.round((12) * Theme.spacingFactor)
    readonly property int itemSpacing: Math.round((4) * Theme.spacingFactor)
    // What does not fit beside the hole goes in a fixed order, the least important first: sound, then the battery's
    // number. taOS button, network, battery and clock always stay. Counted with the real widths of the items.
    readonly property real phoneFree: width - leftRow.anchors.leftMargin - rightRow.anchors.rightMargin - itemSpacing - taosButton.width
        - (networkItem.width + itemSpacing) - (Battery.present ? batteryIcon.width + 2 * batteryItem.hPad + itemSpacing : 0) - rightClock.width
    readonly property real percentNeeds: Battery.present ? batteryPercent.implicitWidth + batteryItem.spacing : 0
    readonly property bool percentFits: !phoneProfile || phoneFree >= percentNeeds
    readonly property bool audioFits: !phoneProfile || phoneFree >= percentNeeds + audioItem.width + itemSpacing

    // The focused window's app name (AppMenu); its group chip comes later.
    property string focusedAppName: typeof AppMenu !== "undefined" && AppMenu !== null ? AppMenu.appName : ""
    property string focusedGroup: ""

    implicitWidth: 1920
    readonly property bool hasSafeArea: safeAreaLeft !== 0 || safeAreaTop !== 0 || safeAreaRight !== 0
    implicitHeight: hasSafeArea ? Math.max(barHeight, 64) : barHeight
    height: implicitHeight

    readonly property string fontFamily: Theme.fontStack
    Accessible.role: Accessible.ToolBar
    Accessible.name: qsTr("taOS status bar")

    Surface { id: surf; anchors.fill: parent; kind: Theme.barSurface; lineSide: root.barEdge === "bottom" ? "top" : "bottom" }
    Scanlines { anchors.fill: parent }
    StripBar {
        anchors.fill: parent
        visible: root.strip
        outputName: root.outputName
        insetTop: surf.insetTop
        insetBottom: surf.insetBottom
    }

    // Left: taOS button, then the reserved slot (fixed width so nothing jumps when it fills).
    Row {
        id: leftRow
        visible: !root.strip
        anchors.left: parent.left
        anchors.leftMargin: Math.max(root.safeAreaLeft, root.sidePadding - 4)  // the mark sits 16 px in, as approved
        anchors.top: parent.top
        anchors.topMargin: root.hasSafeArea ? 10 : surf.insetTop
        anchors.bottom: parent.bottom
        anchors.bottomMargin: root.hasSafeArea ? (root.height - 58) : surf.insetBottom
        spacing: root.itemSpacing

        BarItem {
            id: taosButton
            objectName: "taosButton"
            interactive: true
            accessibleName: qsTr("taOS menu")
            accessibleHint: qsTr("Opens the taOS system menu")
            onActivated: {
                if (root.shade && root.shade.open) root.shade.close()  // the first press only puts the panel away
                else MenuHost.openSystem(root.outputName, taosButton.mapToItem(null, 0, 0).x)
            }
            Rectangle {
                objectName: "taosMark"
                width: 14
                height: 14
                radius: Math.round(5 * Theme.radiusScale)
                color: Theme.accent
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        BarItem {
            id: launcherButton
            objectName: "launcherButton"
            visible: !root.statusInDock && !root.phoneProfile  // the dock has its own; this one is for a screen without a dock
            interactive: true
            accessibleName: qsTr("Apps")
            accessibleHint: qsTr("Opens the app launcher")
            onActivated: Launcher.launch()
            LauncherGlyph { anchors.verticalCenter: parent.verticalCenter }
        }
        BarMenus {
            objectName: "windowSlot"
            id: windowSlot
            visible: !root.phoneProfile
            height: parent.height
            appName: root.focusedAppName
            outputName: root.outputName
            available: Math.max(120, (root.clockPlace === "center" ? root.width / 2 - 100 : rightRow.x - 16)
                                     - leftRow.x - x - (root.clockPlace === "left" ? 180 : 0))
        }
        Loader { active: root.clockPlace === "left"; height: parent.height; sourceComponent: clockItem }
    }

    // Right: status items, then clock and date.
    Row {
        id: rightRow
        visible: !root.strip
        anchors.right: parent.right
        anchors.rightMargin: Math.max(root.safeAreaRight, root.sidePadding)
        anchors.top: parent.top
        anchors.topMargin: root.hasSafeArea ? 10 : surf.insetTop
        anchors.bottom: parent.bottom
        anchors.bottomMargin: root.hasSafeArea ? (root.height - 58) : surf.insetBottom
        spacing: root.itemSpacing

        BarItem {
            id: desktopViewItem
            objectName: "desktopViewItem"
            // Icons or the overview board on the desktop (~/.config/taos/desktop.json, key "mode").
            visible: !root.phoneProfile
            interactive: true
            accessibleName: DesktopView.overview ? qsTr("Desktop view: overview") : qsTr("Desktop view: icons")
            accessibleHint: qsTr("Switches the desktop between icons and the overview board. Shortcut: Meta+Alt+O")
            onActivated: DesktopView.toggle()
            DesktopViewGlyph { on: DesktopView.overview; anchors.verticalCenter: parent.verticalCenter }
        }
        BarItem {
            id: displayItem
            objectName: "displayItem"
            // Only where there is a compositor to ask: the menu is its front end.
            visible: Display.outputs.length > 0 && !root.phoneProfile
            interactive: true
            accessibleName: qsTr("Display and appearance")
            accessibleHint: qsTr("Opens the display menu: scale, refresh rate, dark or light, and the colour theme")
            onActivated: MenuHost.openDisplay(root.outputName, displayItem.mapToItem(null, displayItem.width, 0).x)
            MonitorGlyph { anchors.verticalCenter: parent.verticalCenter }
        }
        BarItem {
            id: networkItem
            objectName: "networkItem"
            visible: !root.statusInDock
            interactive: true
            accessibleName: Network.description
            accessibleHint: qsTr("Opens the Wi-Fi, Ethernet and Bluetooth menu")
            onActivated: MenuHost.openNetwork(root.outputName, networkItem.mapToItem(null, networkItem.width, 0).x)
            NetworkIcon { kind: Network.kind; strength: Network.strength; anchors.verticalCenter: parent.verticalCenter }
        }
        BarItem {
            id: audioItem
            objectName: "audioItem"
            visible: !root.statusInDock && root.audioFits
            // Always there, like the network icon: with no sound server it shows the "none" glyph and the menu says why.
            interactive: true
            accessibleName: Audio.description
            accessibleHint: qsTr("Opens the sound menu")
            onActivated: MenuHost.openAudio(root.outputName, audioItem.mapToItem(null, audioItem.width, 0).x)
            VolumeWheel {}
            VolumeIcon { level: Audio.level; anchors.verticalCenter: parent.verticalCenter }
            Text {
                visible: Audio.hasOutput && !root.phoneProfile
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
            id: batteryItem
            objectName: "batteryItem"
            visible: Battery.present && !root.statusInDock
            accessibleName: Battery.description
            BatteryIcon { id: batteryIcon; percent: Battery.percent; charging: Battery.charging; anchors.verticalCenter: parent.verticalCenter }
            Text {
                id: batteryPercent
                objectName: "batteryPercent"
                visible: root.percentFits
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
        StatusArea {
            objectName: "statusArea"
            visible: !root.phoneProfile
            height: parent.height
            outputName: root.outputName
        }
        Loader { id: rightClock; active: root.clockPlace === "right"; height: parent.height; sourceComponent: clockItem }
    }

    // The clock and date: in the right group (default), at the left after the window name, or centred.
    Component {
        id: clockItem
        BarItem {
            objectName: "clockButton"
            interactive: typeof SystemMenu !== "undefined" && SystemMenu !== null && SystemMenu.canOpenHomePanel
            accessibleName: qsTr("Date and time: %1 %2").arg(Clock.date).arg(Clock.time)
            accessibleHint: qsTr("Opens the home panel")
            onActivated: {
                if (root.shade) root.shade.close()
                SystemMenu.openHomePanel(root.outputName)
            }
            spacing: 8
            Text {
                visible: !root.phoneProfile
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
        active: root.clockPlace === "center" && !root.strip
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: root.hasSafeArea ? 10 : surf.insetTop
        anchors.bottom: parent.bottom
        anchors.bottomMargin: root.hasSafeArea ? (root.height - 58) : surf.insetBottom
        sourceComponent: clockItem
    }
}
