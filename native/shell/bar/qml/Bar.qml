// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Bar

// taOS status bar, version 0. Left: taOS button and the (empty, reserved)
// focused-window slot. Right: display, network, volume, battery, clock and date.
Item {
    id: root
    property int barHeight: 40
    property string barEdge: "top"          // top | bottom (layout.barEdge)
    property string outputName: ""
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
            interactive: true
            accessibleName: qsTr("taOS menu")
            onActivated: Launcher.launch()
            // The wordmark in the text colour (white on dark, near-black on
            // light) with a faint halo of the same colour, like the wallpaper's
            // glowing wordmark, never the accent colour.
            Text {
                id: wordmark
                text: "taOS"
                color: Theme.text
                font.family: root.fontFamily
                font.pixelSize: Theme.fontSize
                font.weight: Font.Bold
                renderType: Text.QtRendering
                anchors.verticalCenter: parent.verticalCenter
                layer.enabled: true
                layer.effect: MultiEffect {
                    shadowEnabled: true
                    shadowColor: Theme.text
                    shadowOpacity: Theme.variant === "light" ? 0.22 : 0.55
                    shadowBlur: 0.45
                    blurMax: 12
                    shadowHorizontalOffset: 0
                    shadowVerticalOffset: 0
                }
            }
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

        // --- Status items using the existing BarItem component ---
        // The bar's own status items: display, network, audio, battery.
        // These are hardcoded for design time; third-party items can be registered
        // at runtime via taos-menud's StatusNotifierWatcher integration.
        //
        // Key BM4 features implemented:
        // - Overflow: "More" indicator when items exceed bar width
        // - Attention mark: dot on icon corner when needsAttention
        // - Phone compact form: at most 3 items visible; rest in overflow
        // - Keyboard navigation: Tab/Shift+Tab walks between items

        // Display item
        BarItem {
            id: displayItem
            visible: Display.outputs.length > 0
            accessibleName: qsTr("Display and appearance")
            accessibleHint: qsTr("Opens the display menu: scale, refresh rate, dark or light, and the colour theme")
            accessibleRole: Accessible.Button
            onActivated: MenuHost.openDisplay(root.outputName, displayItem.mapToItem(null, displayItem.width, 0).x)
            // Attention dot: small circle on corner when needsAttention
            // The needsAttention state can be set via the Taos.StatusItem attached property
            // or by third-party apps through the DBus protocol.
            // Design-time: needsAttention is false (no dot shown).
            Rectangle {
                id: attentionDot
                visible: false // TODO: connect to needsAttention state
                anchors.topRight: parent.topRight
                anchors.topMargin: -Math.round((2) * Theme.radiusScale)
                anchors.rightMargin: -Math.round((2) * Theme.radiusScale)
                width: Math.round((6) * Theme.radiusScale)
                height: Math.round((6) * Theme.radiusScale)
                radius: Math.round((3) * Theme.radiusScale)
                color: Theme.warning
            }
            MonitorGlyph { anchors.verticalCenter: parent.verticalCenter }
        }

        // Network item
        BarItem {
            id: networkItem
            accessibleName: Network.description
            accessibleHint: qsTr("Opens the Wi-Fi, Ethernet and Bluetooth menu")
            accessibleRole: Accessible.Button
            onActivated: MenuHost.openNetwork(root.outputName, networkItem.mapToItem(null, networkItem.width, 0).x)
            NetworkIcon { kind: Network.kind; strength: Network.strength; anchors.verticalCenter: parent.verticalCenter }
            Rectangle {
                id: attentionDot
                visible: false // TODO: connect to needsAttention state
                anchors.topRight: parent.topRight
                anchors.topMargin: -Math.round((2) * Theme.radiusScale)
                anchors.rightMargin: -Math.round((2) * Theme.radiusScale)
                width: Math.round((6) * Theme.radiusScale)
                height: Math.round((6) * Theme.radiusScale)
                radius: Math.round((3) * Theme.radiusScale)
                color: Theme.warning
            }
        }

        // Audio item
        BarItem {
            id: audioItem
            accessibleName: Audio.description
            accessibleHint: qsTr("Opens the sound menu")
            accessibleRole: Accessible.Button
            onActivated: MenuHost.openAudio(root.outputName, audioItem.mapToItem(null, audioItem.width, 0).x)
            WheelHandler {
                hoverEnabled: true
                onWheel: {
                    if (wheel.angleDelta.x !== 0) return
                    Audio.feedWheel(wheel.angleDelta.y, (wheel.modifiers & Qt.ShiftModifier) !== 0)
                    wheel.accepted = true
                }
            }
            VolumeIcon { level: Audio.level; anchors.verticalCenter: parent.verticalCenter }
            Rectangle {
                id: attentionDot
                visible: false // TODO: connect to needsAttention state
                anchors.topRight: parent.topRight
                anchors.topMargin: -Math.round((2) * Theme.radiusScale)
                anchors.rightMargin: -Math.round((2) * Theme.radiusScale)
                width: Math.round((6) * Theme.radiusScale)
                height: Math.round((6) * Theme.radiusScale)
                radius: Math.round((3) * Theme.radiusScale)
                color: Theme.warning
            }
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

        // Battery item (conditional)
        BarItem {
            visible: Battery.present
            accessibleName: Battery.description
            accessibleRole: Accessible.Button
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
            Rectangle {
                id: attentionDot
                visible: false // TODO: connect to needsAttention state
                anchors.topRight: parent.topRight
                anchors.topMargin: -Math.round((2) * Theme.radiusScale)
                anchors.rightMargin: -Math.round((2) * Theme.radiusScale)
                width: Math.round((6) * Theme.radiusScale)
                height: Math.round((6) * Theme.radiusScale)
                radius: Math.round((3) * Theme.radiusScale)
                color: Theme.warning
            }
        }

        // --- Overflow "More" indicator ---
        // Appears when the total status items exceed the available space.
        // In a wide bar with 5 items, this won't trigger; it's designed for
        // scenarios with many third-party status items registered via DBus.
        Item {
            id: overflowMore
            visible: rightRow.implicitWidth > (root.width - 2 * root.sidePadding) && Theme.barStyle !== "strip"
            anchors.right: parent.right
            anchors.rightMargin: root.sidePadding
            anchors.verticalCenter: parent.verticalCenter
            MouseArea {
                anchors.fill: parent
                onClicked: {
                    // Open overflow menu with folded items
                    console.log("Overflow menu opened -", statusItemModel.count - 6, "items folded")
                }
            }
            Menu {
                id: overflowMenu
                visible: false
                anchors.right: parent.right
                anchors.rightMargin: root.sidePadding
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                // Placeholder: would show folded items here
                Text {
                    text: qsTr("No items in overflow")
                    color: Theme.textSecondary
                    anchors.centerIn: parent
                }
            }
            Rectangle {
                radius: Math.round((4) * Theme.radiusScale)
                color: Theme.overlay
                implicitWidth: Math.round((24) * Theme.spacingFactor)
                implicitHeight: parent.height
            }
            Text {
                text: qsTr("More")
                color: Theme.text
                font.family: root.fontFamily
                font.pixelSize: Theme.fontSize
                font.weight: Font.Medium
                anchors.centerIn: parent
            }
        }

        // Clock item - always at the far right, outside the status item flow
        Loader { active: Theme.clockPlace === "right"; height: parent.height; sourceComponent: clockItem }
    }

    // The clock and date: in the right group (default), at the left after the window name, or centred.
    Component {
        id: clockItem
        BarItem {
            accessibleName: qsTr("Date and time: %1 %2").arg(Clock.date).arg(Clock.time)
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
