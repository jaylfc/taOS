// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// One item of the dock, in any zone: an application, a minimised window, the apps item, a system item (search,
// overview, notifications) or a Custom zone widget (downloads, clock). Where it sits comes from the controller
// (Dock.itemSlots); what it looks like from ItemFace (or ClockFace); this file is its behaviour.
Item {
    id: slot
    required property int index
    required property string kind        // app | minimised | apps | system | widget
    required property string key
    required property string zone
    required property string zoneLabel
    required property string island
    required property string itemId
    required property int badge
    required property string name
    required property string icon
    required property bool running
    required property bool focused
    required property bool urgent
    required property bool launching
    required property bool pinned
    required property string accessibleText
    required property string tooltip
    required property string tooltipDetail   // the tip's second line: where the app runs, or the item's readout
    required property int minimisedCount
    required property string location
    required property bool showLocationMark   // the model says the corner mark disambiguates this item
    property Item host
    property Item flowItem

    objectName: "dock-item:" + key
    readonly property bool cells: Theme.dockMode === "cells"        // layout.dock "cells": shaped cells instead of bare icons
    readonly property bool hexCells: cells && Theme.cellShape === "hex"
    readonly property int cellW: 46
    readonly property int cellH: 52
    readonly property bool isMin: kind === "minimised"
    readonly property bool isApp: kind === "app" || kind === "minimised"
    readonly property bool isClock: itemId === "clock"
    readonly property bool isStatus: itemId === "status"
    readonly property bool isPill: itemId === "pill"
    readonly property bool isMetric: zone === "metrics"
    readonly property string islandKey: island
    readonly property bool hovered: press.containsMouse
    readonly property bool pressed: press.pressed

    // The corner mark's letter for an item's location kind: H host, G app group, C container,
    // V vm, R remote, W web. Empty for a host item or when there is no location.
    readonly property string locationLetter: {
        if (location === "" || location === "unknown") return ""
        if (location.startsWith("app-group:")) return "G"
        if (location.startsWith("container:")) return "C"
        if (location.startsWith("vm:")) return "V"
        if (location.startsWith("remote:")) return "R"
        if (location.startsWith("web")) return "W"
        return "H"
    }
    readonly property bool showLocation: kind === "app" && locationLetter !== "" && showLocationMark

    // geometry from the controller: (offset along the strip, length); the cross size is the strip's
    // (expanded pill grows upward above the strip by Dock.pillExtraCross).
    readonly property var geom: Dock.itemSlots[index] || ({ main: 0, length: Dock.cell })
    z: host && (host.editOffsetX(island) !== 0 || host.editOffsetY(island) !== 0) ? 5 : 0
    Behavior on x { enabled: Dock.editing && !Theme.reduceMotion && host && host.editOffsetX(island) === 0; NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    Behavior on y { enabled: Dock.editing && !Theme.reduceMotion && host && host.editOffsetY(island) === 0; NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    x: Dock.vertical ? 0 : geom.main
    y: Dock.vertical ? geom.main : (isPill ? -Dock.pillExtraCross : 0)
    width: Dock.vertical ? flowItem.width : geom.length
    height: Dock.vertical ? geom.length : (flowItem.height + (isPill ? Dock.pillExtraCross : 0))
    function activatePill() { pillFace.activatePrimary() }
    function movePillAction(delta) { return pillFace.moveActionFocus(delta) }
    function pillKey(code) {
        var r = pillFace.card ? pillFace.card.key(code) : ""
        if (r === "next") movePillAction(1)
        return r !== ""
    }

    readonly property bool hasMetrics: typeof Metrics !== "undefined" && Metrics !== null
    readonly property string metricAccessibleName: {
        if (!isMetric || !hasMetrics) return accessibleText
        if (itemId === "agents") return Metrics.agentsWaiting > 0
            ? qsTr("Agents, %1 waiting for you, %2 working, show agents").arg(Metrics.agentsWaiting).arg(Metrics.agentsWorking)
            : qsTr("Agents, %1 working, show agents").arg(Metrics.agentsWorking)
        if (itemId === "cpu") return qsTr("Processor, %1 percent, open Activity").arg(Metrics.cpuPercent)
        if (itemId === "memory") return qsTr("Memory, %1, %2 percent, open Activity").arg(Metrics.memoryUsedText).arg(Metrics.memoryPercent)
        if (itemId === "limits") return Metrics.limitsText === "" ? qsTr("AI limits, %1 percent remaining, open details").arg(Metrics.limitsPrimaryPercent)
                                                                   : qsTr("AI limits, %1, open details").arg(Metrics.limitsText.split("\n").join(". "))
        if (itemId === "disk") return qsTr("Disk, %1 free, open Activity").arg(Metrics.diskFreeText)
        return accessibleText
    }
    readonly property bool kbd: Dock.keyboardActive && host && host.focusIndex === index
    activeFocusOnTab: false
    Accessible.role: isClock ? Accessible.StaticText : Accessible.Button
    Accessible.name: isClock ? accessibleText + ", " + clock.text : isMetric ? metricAccessibleName
                     : isPill && pillFace.spokenRest !== "" ? accessibleText + ", " + pillFace.spokenRest : accessibleText
    Accessible.description: zoneLabel
    Accessible.focusable: true
    Accessible.focused: kbd
    Accessible.onPressAction: isPill ? activatePill() : Dock.activate(index)
    Keys.onReturnPressed: Dock.activate(index)
    Keys.onEnterPressed: Dock.activate(index)
    Keys.onSpacePressed: Dock.activate(index)
    Keys.onMenuPressed: slot.openMenuHere(false)

    // Window previews: true when the panel stands in for this item's tooltip. An item without windows closes it.
    function preview(inside) {
        if (typeof Previews === "undefined" || !Previews || (inside && press.pressed)) return false
        var screen = (slot.Window.window && slot.Window.window.screen) ? slot.Window.window.screen.name : ""
        return Previews.hover(slot.index, inside, screen)
    }
    function dropPreview() { if (typeof Previews !== "undefined" && Previews) Previews.dismiss() }
    function centre() { return slot.mapToItem(host, slot.width / 2, slot.height / 2) }
    function openMenuHere(list) {
        var c = centre()
        Dock.hideTip()
        if (list) Dock.openWindowList(index, c.x, c.y); else Dock.openMenu(index, c.x, c.y)
    }

    Item {
        id: body
        anchors.fill: parent
        opacity: slot.launching ? pulse : 1
        property real pulse: 1
        SequentialAnimation on pulse {
            running: slot.launching && !Theme.reduceMotion
            loops: Animation.Infinite
            NumberAnimation { to: 0.45; duration: 600; easing.type: Easing.InOutSine }
            NumberAnimation { to: 1.0; duration: 600; easing.type: Easing.InOutSine }
        }
        // Magnification: grows towards the pointer, away from the screen edge. Off under reduced motion; never the clock, status, pill or metric islands.
        readonly property real along: slot.geom.main + slot.geom.length / 2
        readonly property real mag: (Dock.magnify && !Theme.reduceMotion && !slot.isClock && !slot.isStatus && !slot.isPill && !slot.isMetric && host.ptrMain > -5000)
            ? 1 + Dock.magnifyLevel / 100 * Math.exp(-Math.pow((along - host.ptrMain) / (Dock.cell * 1.25), 2)) : 1
        readonly property bool appHover: !slot.cells && !slot.isClock && !slot.isStatus && !slot.isPill && !slot.isMetric && slot.hovered && !slot.dragging && !Theme.reduceMotion && !Dock.magnify
        readonly property real targetLift: Theme.reduceMotion ? 0
            : slot.cells ? (slot.hovered ? 3 : 0)
            : appHover ? 5
            : (!Dock.attached && host && host.hoveredZone === slot.islandKey) ? 2 : 0
        property real lift: targetLift
        Behavior on lift {
            enabled: !Theme.reduceMotion
            NumberAnimation {
                duration: body.appHover ? 250 : 350
                easing.type: Easing.OutBack
                easing.overshoot: body.appHover ? 1.6 : 1.5
            }
        }
        scale: mag * (press.pressed && !slot.dragging ? 0.92 : appHover ? 1.22 : 1)
        Behavior on scale {
            enabled: !Theme.reduceMotion && !Dock.magnify
            NumberAnimation { duration: 250; easing.type: Easing.OutBack; easing.overshoot: 1.6 }
        }
        transformOrigin: Dock.position === "bottom" ? Item.Bottom : Dock.position === "left" ? Item.Left : Item.Right
        z: slot.dragging ? 100 : (appHover ? 10 : mag)
        transform: Translate {
            readonly property real editX: slot.host ? slot.host.editOffsetX(slot.island) : 0
            readonly property real editY: slot.host ? slot.host.editOffsetY(slot.island) : 0
            x: editX + (slot.dragging && !Dock.vertical ? slot.dragDelta : 0) + (Dock.position === "left" ? body.lift : Dock.position === "right" ? -body.lift : 0)
            y: editY + (slot.dragging && Dock.vertical ? slot.dragDelta : 0) + (Dock.position === "bottom" ? -body.lift : 0)
        }

        // The icon sits centred in its 32x40 slot, with the indicator pill at bottom 2 px.
        ItemFace {
            id: iconBox
            visible: !slot.isClock && !slot.isStatus && !slot.isPill && !slot.isMetric
            slot: slot
            width: slot.cells ? 24 : Dock.iconSize
            height: width
            x: (slot.width - width) / 2
            y: (slot.height - height) / 2
        }
        ClockFace {
            id: clock
            visible: slot.isClock
            vertical: Dock.vertical
            anchors.fill: parent
            anchors.margins: Math.round(4 * Dock.unit)
        }
        Rectangle {
            visible: slot.isStatus
            anchors.fill: parent
            radius: Math.round(Dock.radius * Theme.radiusScale)
            color: slot.cells ? "transparent" : (slot.pressed ? Theme.pressed : "transparent")
            border.width: (!slot.cells && slot.kbd) ? 2 : 0
            border.color: Theme.focusRing
            Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 120 } }
            StatusFace {   // drawn at the 28 px size, then scaled with the dock
                id: statusFace
                visible: slot.isStatus
                vertical: Dock.vertical
                anchors.centerIn: parent
                width: parent.width / Dock.unit
                height: parent.height / Dock.unit
                scale: Dock.unit
            }
        }
        Rectangle {
            visible: slot.isPill
            anchors.fill: parent
            radius: Math.round((Dock.pillExpanded ? 24 : Dock.radius) * Theme.radiusScale)
            color: "transparent"
            border.width: (!slot.cells && slot.kbd && !Dock.pillExpanded) ? 2 : 0
            border.color: Theme.focusRing
            PillFace {   // the island scales with the dock; the open card is a panel and keeps its size
                id: pillFace
                readonly property real k: Dock.pillExpanded ? 1 : Dock.unit
                visible: slot.isPill
                vertical: Dock.vertical
                keyboardFocused: slot.kbd
                anchors.centerIn: parent
                width: parent.width / k
                height: parent.height / k
                scale: k
            }
        }
        Rectangle {
            visible: slot.isMetric
            anchors.fill: parent
            radius: Math.round(Dock.radius * Theme.radiusScale)
            color: slot.cells ? "transparent" : (slot.pressed ? Theme.pressed : "transparent")
            border.width: (!slot.cells && slot.kbd) ? 2 : 0
            border.color: Theme.focusRing
            MetricFace {
                visible: slot.isMetric
                metricId: slot.itemId
                vertical: Dock.vertical
                onPill: slot.host !== null && slot.host.pills
                anchors.centerIn: parent
                width: parent.width / Dock.unit
                height: parent.height / Dock.unit
                scale: Dock.unit
            }
        }
        Rectangle {   // cells: a small tick under a running app's cell
            visible: slot.cells && slot.running && slot.kind === "app"
            width: 10
            height: 2
            color: slot.focused ? Theme.accent : Theme.accentDim
            x: (slot.width - width) / 2
            y: (slot.height + slot.cellH) / 2 + 2
        }
        Rectangle {   // running (4x3), focused (14x3 accent), wants attention (14x3 amber)
            objectName: "appIndicator"
            visible: !slot.cells && slot.kind === "app" && (slot.running || slot.urgent)
            readonly property int thick: Math.max(2, Math.round(3 * Dock.unit))
            readonly property int extent: Math.max(3, Math.round(((slot.focused || slot.urgent) ? 14 : 4) * Dock.unit))
            width: Dock.vertical ? thick : extent
            height: Dock.vertical ? extent : thick
            radius: thick / 2
            color: slot.urgent ? Theme.attention : slot.focused ? Theme.accent : Theme.textSecondary
            x: Dock.vertical ? (Dock.position === "left" ? 2 : slot.width - width - 2) : (slot.width - width) / 2
            y: Dock.vertical ? (slot.height - height) / 2 : slot.height - height - 2
        }
    }

    MouseArea {
        id: press
        anchors.fill: parent
        z: slot.isPill ? -1 : 0
        hoverEnabled: true
        acceptedButtons: slot.isPill ? Qt.RightButton : (Qt.LeftButton | Qt.RightButton | Qt.MiddleButton)
        property real startMain: 0
        function mainPos(m) { var p = press.mapToItem(slot.flowItem, m.x, m.y); return Dock.vertical ? p.y : p.x }
        onPressed: (m) => {
            slot.dropPreview()   // a click, a menu or a drag: no panel
            if (m.button === Qt.LeftButton) { startMain = mainPos(m); slot.dragDelta = 0 }
        }
        onPositionChanged: (m) => {
            if (Dock.magnify) host.ptrMain = mainPos(m)   // hover moves too (hoverEnabled)
            if (!(pressedButtons & Qt.LeftButton) || slot.zone !== "pinned") return
            var d = mainPos(m) - startMain
            if (!slot.dragging && Math.abs(d) > 10) { slot.dragging = true; tipTimer.stop(); Dock.hideTip() }
            if (slot.dragging) slot.dragDelta = d
        }
        onReleased: (m) => {
            if (!slot.dragging) return
            slot.dragging = false
            slot.longPressed = true   // swallow the click that follows a drag
            // pinned rows are counted from the zone's first row
            var from = slot.index - Dock.model.pinnedStart
            var step = Dock.cell + (Dock.zoneStyle === "pills" && !slot.cells ? Math.round(Dock.iconSize * 9 / 28) : 0)
            var target = Math.max(0, Math.min(Dock.model.pinnedCount - 1, from + Math.round(slot.dragDelta / step)))
            slot.dragDelta = 0
            if (target !== from) Dock.movePinned(from, target)
        }
        onClicked: (m) => {
            if (m.button === Qt.RightButton) slot.openMenuHere(false)
            else if (m.button === Qt.MiddleButton) { if (slot.isApp) Dock.middleClick(slot.index) }
            else if (!slot.longPressed) {
                if (slot.itemId === "status" || slot.itemId === "agents") {   // a panel, on the screen clicked
                    var c = slot.centre()
                    var outName = (slot.Window.window && slot.Window.window.screen) ? slot.Window.window.screen.name : ""
                    if (slot.itemId === "status") Dock.openQuickSettings(c.x, c.y, outName)
                    else Dock.openAgents(c.x, c.y, outName)
                } else {
                    Dock.activate(slot.index)
                }
            }
            slot.longPressed = false
        }
        onPressAndHold: (m) => { if (m.button === Qt.LeftButton && !slot.dragging && slot.isApp) { slot.longPressed = true; slot.openMenuHere(true) } }
        onContainsMouseChanged: {
            var panel = slot.preview(containsMouse)
            if (containsMouse) {
                if (host) host.hoveredZone = slot.islandKey
                if (panel) { tipTimer.stop(); Dock.hideTip() } else tipTimer.restart()
            } else {
                if (host && host.hoveredZone === slot.islandKey) host.hoveredZone = ""
                tipTimer.stop(); Dock.hideTip()
            }
        }
        Timer {
            id: tipTimer
            interval: 450
            onTriggered: {
                var c = slot.centre()
                // the clock's tip is the full date; every other item says its name and its second line
                if (slot.isClock) Dock.showTip(Qt.formatDate(new Date(), Locale.LongFormat), c.x, c.y, "")
                else Dock.showTip(slot.tooltip, c.x, c.y, slot.itemId === "limits" && slot.hasMetrics ? Metrics.limitsText : slot.tooltipDetail)
            }
        }
    }
    property bool longPressed: false
    property bool dragging: false
    property real dragDelta: 0
}
