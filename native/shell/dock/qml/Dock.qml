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
    onHoveredZoneChanged: Dock.setHoveredZone(hoveredZone)
    HoverHandler {
        id: hover
        onHoveredChanged: { Dock.setPointerInside(hovered); if (!hovered) { root.ptrMain = -10000; root.hoveredZone = "" } }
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
        // one strip (dividers, gaps)
        DockGlass { visible: !root.pills && !root.cells; anchors.fill: parent }
        // one pill per zone (glass, content, islands and KWin blur stay locked together with no split jump)
        Repeater {
            model: root.pills ? Dock.zoneRects : []
            delegate: DockGlass {
                required property var modelData
                readonly property bool isPillZone: modelData.zone === "pill"
                objectName: "dock-zone:" + modelData.zone
                x: modelData.x; y: modelData.y; width: modelData.width; height: modelData.height
                customRadius: isPillZone && Dock.pillExpanded ? 24 : -1
                property real islandLift: (!Theme.reduceMotion && !Dock.attached && root.hoveredZone === modelData.zone) ? 2 : 0
                Behavior on islandLift {
                    enabled: !Theme.reduceMotion
                    NumberAnimation { duration: 350; easing.type: Easing.OutBack; easing.overshoot: 1.5 }
                }
                transform: Translate {
                    x: Dock.position === "left" ? islandLift : Dock.position === "right" ? -islandLift : 0
                    y: Dock.position === "bottom" ? -islandLift : 0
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
            Repeater {
                id: items
                model: Dock.model
                delegate: DockItem {
                    host: root
                    flowItem: itemsLayer
                }
            }
        }
    }
}
