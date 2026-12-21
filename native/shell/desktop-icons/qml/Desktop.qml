// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.DesktopIcons

// One output's desktop: the icons, the rubber band, the keyboard, and the empty space that answers right-click.
// Everything it does goes through `Desk` (the engine) and `desk` (this output's layout and selection), the same
// calls the CLI and agents use.
FocusScope {
    id: root
    required property var desk
    property string renaming: ""          // the key being renamed
    property bool dragging: false
    property real dragDX: 0
    property real dragDY: 0
    property string dropKey: ""
    property string typed: ""
    property string error: ""
    property bool keyboardMode: false     // the focus ring shows only while the keyboard drives the desktop

    objectName: "desktop:" + desk.output
    focus: true
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Desktop")
    Accessible.description: qsTr("%n item(s)", "", repeater.count)

    onWidthChanged: desk.setAreaSize(width, height)
    onHeightChanged: desk.setAreaSize(width, height)
    Component.onCompleted: desk.setAreaSize(width, height)

    // The desktop's own keys live on `keySink`: after a rename the scope would otherwise hand the keys back to the
    // (hidden) rename field, which would swallow Delete and the arrows.
    function takeKeys() { keySink.forceActiveFocus() }
    Item { id: keySink; focus: true; Accessible.ignored: true }

    function keysForMenu(key) {
        if (key === "") return []
        if (desk.selectedKeys.indexOf(key) < 0) desk.select(key, "only")
        return desk.selectedKeys
    }
    function openMenuAt(x, y, key) { Desk.requestMenu(desk.output, x, y, keysForMenu(key)) }
    function beginRename(key) {
        if (key === "home" || key === "trash" || key === "") return
        desk.select(key, "only")
        root.renaming = key
    }

    Connections {
        target: Desk
        function onRenameRequested(key) { if (root.desk.positionOf(key).x >= 0) root.beginRename(key) }
        function onSelectRequested(key) { if (root.desk.positionOf(key).x >= 0) { root.desk.select(key, "only"); root.takeKeys() } }
        function onErrorRaised(message) { root.error = message; errorTimer.restart() }
    }
    Timer { id: typeTimer; interval: 1000; onTriggered: root.typed = "" }
    Timer { id: errorTimer; interval: 5000; onTriggered: root.error = "" }

    // Empty space: rubber band, clear selection, the desktop menu.
    MouseArea {
        id: space
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        property point origin
        property bool banding: false
        onPressed: (m) => {
            root.keyboardMode = false
            root.takeKeys()   // a rename in progress loses focus here and keeps its name (as a click elsewhere does)
            if (m.button === Qt.RightButton) { root.openMenuAt(m.x, m.y, ""); return }
            origin = Qt.point(m.x, m.y)
            banding = true
            if (!(m.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))) root.desk.clearSelection()
        }
        onPositionChanged: (m) => {
            if (!banding) return
            band.x = Math.min(origin.x, m.x); band.y = Math.min(origin.y, m.y)
            band.width = Math.abs(m.x - origin.x); band.height = Math.abs(m.y - origin.y)
            band.visible = band.width > 3 || band.height > 3
            if (band.visible) root.desk.selectRect(band.x, band.y, band.width, band.height, m.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))
        }
        onReleased: { banding = false; band.visible = false }
    }
    Rectangle {
        id: band
        visible: false
        color: Theme.selection
        border.width: 1
        border.color: Theme.accent
        radius: Theme.radius(4)
        z: 20
    }

    Repeater {
        id: repeater
        model: root.desk
        delegate: IconTile {
            id: t
            desktop: root
            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                enabled: !t.editing
                property point pressAt
                property bool moved: false
                property bool wasSelected: false
                onPressed: (m) => {
                    root.keyboardMode = false
                    root.takeKeys()
                    pressAt = mapToItem(root, m.x, m.y)
                    moved = false
                    wasSelected = t.selected
                    if (m.button === Qt.RightButton) { root.openMenuAt(pressAt.x, pressAt.y, t.key); return }
                    if (m.modifiers & Qt.ControlModifier) root.desk.select(t.key, "toggle")
                    else if (m.modifiers & Qt.ShiftModifier) root.desk.select(t.key, "range")
                    else if (!t.selected) root.desk.select(t.key, "only")
                    else root.desk.current = t.key
                }
                onPositionChanged: (m) => {
                    if (!(m.buttons & Qt.LeftButton) || !t.selected) return
                    const p = mapToItem(root, m.x, m.y)
                    if (!moved && Math.abs(p.x - pressAt.x) + Math.abs(p.y - pressAt.y) < 6) return
                    moved = true
                    root.dragging = true
                    root.dragDX = p.x - pressAt.x
                    root.dragDY = p.y - pressAt.y
                    const under = root.desk.itemAt(p.x, p.y)
                    root.dropKey = under !== "" && !root.desk.selectedKeys.includes(under) && Desk.canDropOn(under) ? under : ""
                }
                onReleased: (m) => {
                    if (m.button !== Qt.LeftButton) return
                    if (root.dragging) {
                        const keys = root.desk.selectedKeys
                        if (root.dropKey !== "") Desk.dropOn(root.dropKey, keys)
                        else root.desk.moveSelection(t.key, t.cellX + root.dragDX + width / 2, t.cellY + root.dragDY + Desk.iconSize / 2)
                        root.dragging = false; root.dragDX = 0; root.dragDY = 0; root.dropKey = ""
                        return
                    }
                    if (m.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)) return
                    if (Desk.singleClick) { Desk.open([t.key]); return }
                    if (wasSelected && root.desk.selectedCount > 1) root.desk.select(t.key, "only")
                    else if (wasSelected && m.y > Desk.iconSize + 8) renameDelay.restart()   // a slow second click on the label
                }
                onDoubleClicked: (m) => { renameDelay.stop(); if (m.button === Qt.LeftButton && !Desk.singleClick) Desk.open(root.desk.selectedKeys) }
                Timer { id: renameDelay; interval: 550; onTriggered: root.beginRename(t.key) }
            }
        }
    }

    // A refused action, said plainly at the top of the desktop and read out.
    Rectangle {
        visible: root.error !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.round(16 * Theme.spacingFactor)
        width: Math.min(parent.width - 64, errText.implicitWidth + 32)
        height: errText.implicitHeight + 16
        radius: Theme.radius(10)
        color: Theme.raised
        border.width: 1
        border.color: Theme.glassStroke
        z: 30
        Text {
            id: errText
            anchors.centerIn: parent
            width: Math.min(implicitWidth, parent.parent.width - 96)
            wrapMode: Text.Wrap
            text: root.error
            color: Theme.text
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize
            Accessible.role: Accessible.AlertMessage
            Accessible.name: root.error
        }
    }

    function move(dir, extend) {
        const next = desk.neighbour(desk.current, dir)
        if (next === "") return
        desk.select(next, extend ? "range" : "only")
    }
    Keys.onPressed: (e) => {
        if (renaming !== "") return
        keyboardMode = true
        const ctrl = e.modifiers & Qt.ControlModifier, shift = e.modifiers & Qt.ShiftModifier
        const sel = desk.selectedKeys
        e.accepted = true
        if (e.key === Qt.Key_Left) move("left", shift)
        else if (e.key === Qt.Key_Right) move("right", shift)
        else if (e.key === Qt.Key_Up) move("up", shift)
        else if (e.key === Qt.Key_Down && ctrl) Desk.open(sel)
        else if (e.key === Qt.Key_Down) move("down", shift)
        else if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && (e.modifiers & Qt.AltModifier)) Desk.runRow("file.properties", sel)
        else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) Desk.open(sel)
        else if (e.key === Qt.Key_Delete) Desk.trash(sel)
        else if (e.key === Qt.Key_F2 && sel.length === 1) beginRename(sel[0])
        else if (e.key === Qt.Key_A && ctrl) desk.selectAll()
        else if (e.key === Qt.Key_C && ctrl) Desk.copy(sel)
        else if (e.key === Qt.Key_V && ctrl) Desk.runRow("desktop.paste", [])
        else if (e.key === Qt.Key_N && ctrl && shift) Desk.runRow("desktop.new-folder", [])
        else if (e.key === Qt.Key_Escape) desk.clearSelection()
        else if (e.key === Qt.Key_Menu || (e.key === Qt.Key_F10 && shift)) {
            const k = desk.current !== "" && sel.indexOf(desk.current) >= 0 ? desk.current : ""
            const p = k !== "" ? desk.positionOf(k) : Qt.point(width / 2, height / 2)
            openMenuAt(k !== "" ? p.x + Desk.cellWidth / 2 : p.x, k !== "" ? p.y + Desk.iconSize : p.y, k)
        } else if (e.text.length === 1 && e.text.trim() !== "" && !ctrl) {
            typed += e.text
            typeTimer.restart()
            const hit = desk.matchPrefix(typed, desk.current)
            if (hit !== "") desk.select(hit, "only")
        } else e.accepted = false
    }
}
