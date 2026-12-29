// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Dock

// The Dock settings popover: position, floating or attached, auto-hide, size, magnification and the
// tiling and output options. Every choice applies at once (the dock follows dock.json live).
FocusScope {
    id: root
    property real anchorX: 0
    property real anchorY: 0
    property string edge: "bottom"
    readonly property string fontFamily: Theme.fontStack
    readonly property bool dark: Theme.variant !== "light"
    focus: true
    Accessible.role: Accessible.Pane
    Accessible.name: "Dock settings"
    Keys.onEscapePressed: Dock.closeMenu()
    Component.onCompleted: { forceActiveFocus(); if (!Theme.reduceMotion) openAnim.start(); else panel.opacity = 1 }

    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: Dock.closeMenu(); Accessible.ignored: true }

    // A row of exclusive choices.
    component Choice: Item {
        id: ch
        property string label
        property string key
        property var options: []        // [{text, value}]
        readonly property string current: String(DockSettings[key])
        width: parent ? parent.width : 0
        height: 52
        Text {
            text: ch.label
            color: Theme.textSecondary
            font.family: root.fontFamily
            font.pixelSize: 12
            x: 4
        }
        Row {
            y: 20
            spacing: 4
            Repeater {
                model: ch.options
                delegate: Rectangle {
                    required property var modelData
                    readonly property bool on: ch.current === modelData.value
                    width: (ch.width - 4 * (ch.options.length - 1)) / ch.options.length
                    height: 28
                    radius: 8
                    color: on ? Theme.selection : (m.containsMouse ? Theme.hover : Theme.raised)
                    border.width: activeFocus ? 2 : 1
                    border.color: activeFocus ? Theme.focusRing : Theme.hairline
                    activeFocusOnTab: true
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: ch.label + ": " + modelData.text
                    Accessible.checked: on
                    Accessible.onPressAction: Dock.setSetting(ch.key, modelData.value)
                    Keys.onReturnPressed: Dock.setSetting(ch.key, modelData.value)
                    Keys.onSpacePressed: Dock.setSetting(ch.key, modelData.value)
                    Text {
                        anchors.centerIn: parent
                        text: modelData.text
                        color: Theme.text
                        font.family: root.fontFamily
                        font.pixelSize: 13
                        font.weight: on ? Font.DemiBold : Font.Normal
                    }
                    MouseArea { id: m; anchors.fill: parent; hoverEnabled: true; onClicked: Dock.setSetting(ch.key, modelData.value) }
                }
            }
        }
    }

    Item {
        id: panel
        width: 300
        height: col.implicitHeight + 24
        opacity: 0
        readonly property int largestDock: 92 + 28 + 12   // a 64 px dock and its gap
        x: edge === "left" ? largestDock
         : edge === "right" ? root.width - width - largestDock
         : Math.max(8, Math.min(root.width - width - 8, root.anchorX - width / 2))
        y: edge === "bottom" ? Math.max(8, root.height - height - largestDock)
         : Math.max(8, Math.min(root.height - height - 8, root.anchorY - height / 2))
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
        NumberAnimation { id: openAnim; target: panel; property: "opacity"; from: 0; to: 1; duration: 140; easing.type: Easing.OutCubic }

        // MultiEffect draws its source as well. With real blur that opaque copy would hide the glass, so the mask cuts the
        // panel out and only the shadow around it stays. The source has its own margin: source and mask are the same picture.
        Item {
            id: shadowSource
            anchors.fill: parent
            anchors.margins: -48
            visible: false
            layer.enabled: true
            Rectangle { anchors.fill: parent; anchors.margins: 48; radius: 14; color: Theme.ground }
        }
        MultiEffect {
            anchors.fill: shadowSource
            source: shadowSource
            autoPaddingEnabled: false
            shadowEnabled: true
            shadowColor: "black"
            shadowOpacity: root.dark ? 0.45 : 0.28
            shadowBlur: 1.0
            shadowVerticalOffset: 8
            maskEnabled: Theme.compositorBlur && Theme.dockSurface === "translucent"
            maskSource: shadowSource
            maskInverted: true
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
        }
        Rectangle {
            objectName: "glassPanel"
            anchors.fill: parent
            radius: 14
            color: (Theme.compositorBlur && Theme.dockSurface === "translucent") ? "transparent"
                 : Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, root.dark ? 0.90 : 0.94)
            gradient: (Theme.compositorBlur && Theme.dockSurface === "translucent") ? settingsBlurGrad : null
            Gradient {
                id: settingsBlurGrad
                GradientStop { position: 0.0; color: Theme.glassBlurTop }
                GradientStop { position: 1.0; color: Theme.glassBlurBottom }
            }
            border.width: 1
            border.color: (Theme.compositorBlur && Theme.dockSurface === "translucent") ? Theme.glassRimTop : Theme.glassStroke
        }
        Column {
            id: col
            x: 14
            y: 12
            width: parent.width - 28
            spacing: 6
            Text { text: "Dock settings"; color: Theme.text; font.family: root.fontFamily; font.pixelSize: 15; font.weight: Font.DemiBold; bottomPadding: 6 }
            Choice { label: "Position"; key: "position"; options: [{text: "Bottom", value: "bottom"}, {text: "Left", value: "left"}, {text: "Right", value: "right"}] }
            Choice { label: "Style"; key: "attached"; options: [{text: "Floating", value: "false"}, {text: "Attached", value: "true"}] }
            DockSliderRow {
                objectName: "dock-settings-size"
                label: qsTr("Size"); key: "size"; from: 20; to: 64; chosen: DockSettings.sizePx
                lowText: qsTr("Small"); highText: qsTr("Large"); spoken: qsTr("%1 pixels").arg(chosen)
            }
            DockSliderRow {
                objectName: "dock-settings-magnify"
                label: qsTr("Magnification"); key: "magnify"; chosen: DockSettings.magnifyLevel
                lowText: qsTr("Off"); highText: qsTr("Large"); spoken: chosen === 0 ? qsTr("Off") : qsTr("%1 percent").arg(chosen)
            }
            Choice { label: "Hide automatically"; key: "autohide"; options: [{text: "Off", value: "false"}, {text: "On", value: "true"}] }
            Choice { label: "Hide while tiling"; key: "hideInTiling"; options: [{text: "Off", value: "false"}, {text: "On", value: "true"}] }
            Choice { label: "Show on"; key: "outputs"; options: [{text: "Main display", value: "primary"}, {text: "All displays", value: "all"}] }
            Choice { label: "Zone style"; key: "zoneStyle"; options: [{text: "Theme", value: "theme"}, {text: "Pills", value: "pills"}, {text: "Dividers", value: "dividers"}, {text: "Gaps", value: "gaps"}] }
            // the four zones: each a switch (several can be on)
            Item {
                id: zonesRow
                width: parent.width
                height: 52
                readonly property var zones: [{id: "system", text: "System"}, {id: "pinned", text: "Pinned"}, {id: "open", text: "Open"}, {id: "custom", text: "Custom"}]
                Text { text: "Zones"; color: Theme.textSecondary; font.family: root.fontFamily; font.pixelSize: 12; x: 4 }
                Row {
                    y: 20
                    spacing: 4
                    Repeater {
                        model: zonesRow.zones
                        delegate: Rectangle {
                            required property var modelData
                            readonly property bool on: DockSettings.zonesShown[modelData.id] === true
                            width: (zonesRow.width - 12) / 4
                            height: 28
                            radius: 8
                            color: on ? Theme.selection : (zm.containsMouse ? Theme.hover : Theme.raised)
                            border.width: activeFocus ? 2 : 1
                            border.color: activeFocus ? Theme.focusRing : Theme.hairline
                            activeFocusOnTab: true
                            objectName: "dock-settings-zone:" + modelData.id
                            Accessible.role: Accessible.CheckBox
                            Accessible.name: "Show the " + modelData.text + " zone"
                            Accessible.checkable: true
                            Accessible.checked: on
                            Accessible.onToggleAction: DockSettings.setZoneShown(modelData.id, !on)
                            Accessible.onPressAction: DockSettings.setZoneShown(modelData.id, !on)
                            Keys.onReturnPressed: DockSettings.setZoneShown(modelData.id, !on)
                            Keys.onSpacePressed: DockSettings.setZoneShown(modelData.id, !on)
                            Text {
                                anchors.centerIn: parent
                                text: modelData.text
                                color: Theme.text
                                font.family: root.fontFamily
                                font.pixelSize: 13
                                font.weight: parent.on ? Font.DemiBold : Font.Normal
                            }
                            MouseArea { id: zm; anchors.fill: parent; hoverEnabled: true; onClicked: DockSettings.setZoneShown(modelData.id, !parent.on) }
                        }
                    }
                }
            }
            // Measuring islands: each can be switched on/off independently (persisted in dock.json).
            // Islands without a live source (such as AI limits with no plan to show) are hidden here too.
            Item {
                id: metricsRow
                width: parent.width
                height: 52
                readonly property bool showLimits: typeof Metrics !== "undefined" && Metrics !== null && Metrics.limitsAvailable
                readonly property var metrics: {
                    var list = [
                        {id: "agents", text: qsTr("Agents")},
                        {id: "cpu", text: qsTr("Processor")},
                        {id: "memory", text: qsTr("Memory")}
                    ]
                    if (showLimits) list.push({id: "limits", text: qsTr("AI limits")})
                    list.push({id: "disk", text: qsTr("Disk")})
                    return list
                }
                Text { text: qsTr("Measuring islands"); color: Theme.textSecondary; font.family: root.fontFamily; font.pixelSize: 12; x: 4 }
                Row {
                    y: 20
                    spacing: 4
                    Repeater {
                        model: metricsRow.metrics
                        delegate: Rectangle {
                            required property var modelData
                            readonly property bool on: DockSettings.metricsShown[modelData.id] !== false
                            width: (metricsRow.width - 4 * (metricsRow.metrics.length - 1)) / metricsRow.metrics.length
                            height: 28
                            radius: 8
                            color: on ? Theme.selection : (mm.containsMouse ? Theme.hover : Theme.raised)
                            border.width: activeFocus ? 2 : 1
                            border.color: activeFocus ? Theme.focusRing : Theme.hairline
                            activeFocusOnTab: true
                            objectName: "dock-settings-metric:" + modelData.id
                            Accessible.role: Accessible.CheckBox
                            Accessible.name: qsTr("Show the %1 island").arg(modelData.text)
                            Accessible.checkable: true
                            Accessible.checked: on
                            Accessible.onToggleAction: DockSettings.setMetricShown(modelData.id, !on)
                            Accessible.onPressAction: DockSettings.setMetricShown(modelData.id, !on)
                            Keys.onReturnPressed: DockSettings.setMetricShown(modelData.id, !on)
                            Keys.onSpacePressed: DockSettings.setMetricShown(modelData.id, !on)
                            Text {
                                anchors.centerIn: parent
                                text: modelData.text
                                color: Theme.text
                                font.family: root.fontFamily
                                font.pixelSize: 12
                                font.weight: parent.on ? Font.DemiBold : Font.Normal
                            }
                            MouseArea { id: mm; anchors.fill: parent; hoverEnabled: true; onClicked: DockSettings.setMetricShown(modelData.id, !parent.on) }
                        }
                    }
                }
            }
        }
    }
}
