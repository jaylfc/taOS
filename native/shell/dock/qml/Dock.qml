// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The dock strip: four zones (System, Pinned, Open, Custom) on one surface, drawn as separate pills, one strip with
// dividers, or one strip with gaps (Dock.zoneStyle; the theme decides unless the person did). The surface is exactly
// the strip (plus magnification headroom when that is on); the strip slides along its cross axis to hide. All geometry
// comes from the controller (Dock.zoneRects, Dock.itemSlots); colours come from Theme only.
Item {
    id: root
    readonly property string fontFamily: Theme.fontStack
    readonly property bool dark: Theme.variant !== "light"
    readonly property bool hidden: Dock.autohide && !Dock.revealed
    readonly property bool cells: Theme.dockMode === "cells"
    readonly property bool pills: Dock.zoneStyle === "pills" && !cells

    Accessible.role: Accessible.ToolBar
    Accessible.name: qsTr("Dock")
    objectName: "dock"

    // Pointer position along the strip (in the strip's coordinates), for magnification, and hovered island for 2 px lift.
    property real ptrMain: -10000
    property string hoveredZone: ""
    // Customise the dock: how far a section being dragged stands from its place (by the island it is drawn in).
    function sectionOfIsland(island) { return island.startsWith("metric:") ? island.substring(7) : island }
    function editOffsetX(island) { return editLayer.item ? editLayer.item.offsetX(sectionOfIsland(island)) : 0 }
    function editOffsetY(island) { return editLayer.item ? editLayer.item.offsetY(sectionOfIsland(island)) : 0 }
    onHoveredZoneChanged: Dock.setHoveredZone(hoveredZone)
    HoverHandler {
        id: hover
        onHoveredChanged: {
            Dock.setPointerInside(hovered)
            if (typeof Previews !== "undefined" && Previews) Previews.hoverDock(hovered)
            if (!hovered) { root.ptrMain = -10000; root.hoveredZone = "" }
        }
        onPointChanged: {
            if (!hovered) return
            var p = strip.mapFromItem(root, point.position.x, point.position.y)
            root.ptrMain = Dock.vertical ? p.y : p.x
        }
    }

    // Keyboard (Super+D gives the dock the keyboard): arrows move through every item, across zones; Ctrl+arrows (or
    // Page Up and Page Down) jump to the next zone; Home and End; Enter or Space activates; Menu (or Shift+F10) opens
    // the item's menu, Ctrl+Menu (or Ctrl+Shift+F10) the dock's own menu; Escape leaves.
    property int focusIndex: -1
    focus: Dock.keyboardActive
    function move(d) {
        var n = Dock.model.count
        if (n === 0) return
        focusIndex = focusIndex < 0 ? (d > 0 ? 0 : n - 1) : (focusIndex + d + n) % n
    }
    function jumpZone(d) {
        var z = Dock.zoneRects
        if (z.length === 0) return
        var cur = 0
        for (var i = 0; i < z.length; ++i) if (focusIndex >= z[i].first && focusIndex < z[i].first + z[i].count) cur = i
        focusIndex = z[(cur + d + z.length) % z.length].first
    }
    function stripMenu() {
        var c = strip.mapToItem(root, strip.width / 2, strip.height / 2)
        Dock.hideTip()
        Dock.openStripMenu(c.x, c.y)
    }
    Connections {
        target: Dock
        function onEditingChanged() { if (Dock.editing && typeof Pill !== "undefined" && Pill && Pill.cardShown) Pill.setOpen(false) }
        function onKeyboardActiveChanged() {
            if (Dock.keyboardActive) { root.forceActiveFocus(); root.focusIndex = 0 }
            else root.focusIndex = -1
        }
    }
    // A card opened with the mouse holds the keyboard (dockcard.h) only so that it can lose it: of its keys, only
    // Escape does anything. Driving the dock with keys stays with Super+D.
    readonly property bool cardHeld: typeof Pill !== "undefined" && Pill !== null && Pill.cardShown && !Dock.keyboardActive
    onCardHeldChanged: if (cardHeld) forceActiveFocus()
    Keys.onPressed: (e) => {
        if (cardHeld) {
            if (e.key === Qt.Key_Escape) Pill.setOpen(false)
            e.accepted = true
            return
        }
        var ctrl = e.modifiers & Qt.ControlModifier
        var back = Dock.vertical ? Qt.Key_Up : Qt.Key_Left
        var fwd = Dock.vertical ? Qt.Key_Down : Qt.Key_Right
        // Window previews: while the panel has the keys they go there; the arrow away from the screen edge opens it.
        var previews = typeof Previews !== "undefined" ? Previews : null
        var inward = Dock.position === "left" ? Qt.Key_Right : Dock.position === "right" ? Qt.Key_Left : Qt.Key_Up
        var screen = (root.Window.window && root.Window.window.screen) ? root.Window.window.screen.name : ""
        if (previews && previews.keyboard && previews.key(e.key, e.modifiers)) { e.accepted = true; return }
        if (previews && !ctrl && e.key === inward && focusIndex >= 0 && previews.openFromKeyboard(focusIndex, screen)) { e.accepted = true; return }
        var pillItem = focusIndex >= 0 ? items.itemAt(focusIndex) : null
        if (!ctrl && pillItem && pillItem.isPill && Dock.pillExpanded && pillItem.pillKey(e.key)) e.accepted = true
        else if (e.key === back || e.key === fwd) {
            var delta = e.key === fwd ? 1 : -1
            var focusedItem = focusIndex >= 0 ? items.itemAt(focusIndex) : null
            if (!ctrl && focusedItem && focusedItem.isPill && Dock.pillExpanded && focusedItem.movePillAction(delta)) {
                e.accepted = true
                return
            }
            if (ctrl) jumpZone(delta); else move(delta)
            e.accepted = true
        }
        else if (e.key === Qt.Key_PageDown || e.key === Qt.Key_PageUp) { jumpZone(e.key === Qt.Key_PageDown ? 1 : -1); e.accepted = true }
        else if (e.key === Qt.Key_Tab) { move(1); e.accepted = true }
        else if (e.key === Qt.Key_Backtab) { move(-1); e.accepted = true }
        else if (e.key === Qt.Key_Home) { focusIndex = 0; e.accepted = true }
        else if (e.key === Qt.Key_End) { focusIndex = Dock.model.count - 1; e.accepted = true }
        else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter || e.key === Qt.Key_Space) {
            if (e.isAutoRepeat) { e.accepted = true; return }
            if (focusIndex >= 0) {
                var cur = items.itemAt(focusIndex)
                if (cur && cur.isPill) cur.activatePill()
                else Dock.activate(focusIndex)
            }
            e.accepted = true
        }
        else if (e.key === Qt.Key_Menu || (e.key === Qt.Key_F10 && (e.modifiers & Qt.ShiftModifier))) {
            if (ctrl) stripMenu()
            else { var it = items.itemAt(focusIndex); if (it) it.openMenuHere(false) }
            e.accepted = true
        }
        else if (e.key === Qt.Key_Escape) {
            if (typeof Pill !== "undefined" && Pill && Pill.cardShown) Pill.setOpen(false)  // the card first
            else Dock.releaseKeyboard()
            e.accepted = true
        }
    }

    Item {
        id: strip
        x: Dock.stripRect.x
        y: Dock.stripRect.y
        width: Dock.stripRect.width
        height: Dock.stripRect.height
        property real slide: root.hidden ? Dock.slideDistance : 0
        Behavior on slide { enabled: !Theme.reduceMotion; NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
        transform: Translate {
            x: Dock.position === "left" ? -strip.slide : Dock.position === "right" ? strip.slide : 0
            y: Dock.position === "bottom" ? strip.slide : 0
        }
        opacity: root.hidden && Theme.reduceMotion ? 0 : 1

        // empty dock space and the gaps between zones: a right click opens the dock's own menu
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.RightButton
            onClicked: (m) => { var c = mapToItem(root, m.x, m.y); Dock.hideTip(); Dock.openStripMenu(c.x, c.y) }
            Accessible.ignored: true
        }
        // empty space between two sections: dragged away from the screen edge the dock grows, towards it it shrinks
        MouseArea {
            id: sizeHandle
            objectName: "dockSizeHandle"
            enabled: !Dock.editing
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton
            hoverEnabled: true
            property bool overGap: false
            property real startDistance: 0
            property int startSize: 0
            property int size: 0
            function inGap(x, y) {
                var z = Dock.zoneRects
                var p = Dock.vertical ? y : x
                for (var i = 0; i + 1 < z.length; ++i) {
                    var end = Dock.vertical ? z[i].y + z[i].height : z[i].x + z[i].width
                    if (p >= end && p < (Dock.vertical ? z[i + 1].y : z[i + 1].x)) return true
                }
                return false
            }
            // from the screen edge, which stays put while the surface grows
            function edgeDistance(m) {
                var p = mapToItem(root, m.x, m.y)
                return Dock.position === "left" ? p.x : Dock.position === "right" ? root.width - p.x : root.height - p.y
            }
            function step(d) { Dock.commitSetting("size", Math.max(20, Math.min(64, Dock.sizePx + d))) }
            cursorShape: overGap || pressed ? (Dock.vertical ? Qt.SizeHorCursor : Qt.SizeVerCursor) : Qt.ArrowCursor
            onPressed: (m) => {
                if (!inGap(m.x, m.y)) { m.accepted = false; return }
                Dock.hideTip()
                startDistance = edgeDistance(m)
                startSize = size = Dock.sizePx
            }
            onPositionChanged: (m) => {
                if (!pressed) { overGap = inGap(m.x, m.y); return }
                // half a pixel of icon per pixel of pointer: the strip's edge stays near the pointer
                var next = Math.max(20, Math.min(64, startSize + Math.round((edgeDistance(m) - startDistance) / 2)))
                if (next !== size) { size = next; Dock.previewSetting("size", size) }
            }
            onExited: overGap = false
            onReleased: Dock.commitSetting("size", size)
            onCanceled: Dock.endPreview()
            Accessible.role: Accessible.Slider
            Accessible.name: qsTr("Dock size")
            Accessible.description: qsTr("%1 pixels. Drag the space between two sections, or use Customise the dock").arg(Dock.sizePx)
            Accessible.onIncreaseAction: step(2)
            Accessible.onDecreaseAction: step(-2)
        }
        // one strip (dividers, gaps)
        DockGlass { visible: !root.pills && !root.cells; anchors.fill: parent }
        // one pill per zone (glass, content, islands and KWin blur stay locked together with no split jump)
        Repeater {
            model: root.pills ? Dock.zoneRects.length : 0
            delegate: DockGlass {
                required property int index
                readonly property var modelData: Dock.zoneRects[index] || ({ zone: "", x: 0, y: 0, width: 0, height: 0 })
                // while customising, sections slide to make room, under the one in the hand
                z: root.editOffsetX(modelData.zone) !== 0 || root.editOffsetY(modelData.zone) !== 0 ? 1 : 0
                Behavior on x { enabled: Dock.editing && !Theme.reduceMotion && root.editOffsetX(modelData.zone) === 0; NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                Behavior on y { enabled: Dock.editing && !Theme.reduceMotion && root.editOffsetY(modelData.zone) === 0; NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                readonly property bool isPillZone: modelData.zone === "pill"
                objectName: "dock-zone:" + modelData.zone
                x: modelData.x; y: modelData.y; width: modelData.width; height: modelData.height
                customRadius: isPillZone && Dock.pillExpanded ? 24 : -1
                // While an agent waits for an answer the agents island turns amber.
                Rectangle {
                    objectName: "metricAgentsWaiting"
                    visible: parent.modelData.zone === "metric:agents" && typeof Metrics !== "undefined" && Metrics !== null && Metrics.agentsWaiting > 0
                    anchors.fill: parent
                    radius: Math.min(width, height) / 2
                    color: "transparent"
                    border.width: 2
                    border.color: Theme.attention
                    Rectangle { anchors.fill: parent; radius: parent.radius; color: Theme.attention; opacity: 0.2 }
                }
                property real islandLift: (!Theme.reduceMotion && !Dock.attached && root.hoveredZone === modelData.zone) ? 2 : 0
                Behavior on islandLift {
                    enabled: !Theme.reduceMotion
                    NumberAnimation { duration: 350; easing.type: Easing.OutBack; easing.overshoot: 1.5 }
                }
                transform: Translate {
                    x: (Dock.position === "left" ? islandLift : Dock.position === "right" ? -islandLift : 0) + root.editOffsetX(modelData.zone)
                    y: (Dock.position === "bottom" ? -islandLift : 0) + root.editOffsetY(modelData.zone)
                }
            }
        }
        // dividers: a hairline across the strip between two zones
        Repeater {
            model: Dock.zoneStyle === "dividers" && !root.cells ? Dock.dividers : []
            delegate: Rectangle {
                required property var modelData
                readonly property real len: Dock.iconSize * 0.6
                x: Dock.vertical ? (strip.width - len) / 2 : modelData
                y: Dock.vertical ? modelData : (strip.height - len) / 2
                width: Dock.vertical ? len : 1
                height: Dock.vertical ? 1 : len
                color: Theme.hairline
            }
        }

        Item {
            id: itemsLayer
            z: 1
            anchors.fill: parent
            enabled: !Dock.editing       // nothing starts and nothing opens while the dock is customised
            Repeater {
                id: items
                model: Dock.model
                delegate: DockItem {
                    host: root
                    flowItem: itemsLayer
                }
            }
        }
        Loader {
            id: editLayer
            z: 3
            anchors.fill: parent
            active: Dock.editing
            sourceComponent: DockEditLayer {}
        }
    }
}
