// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Dock

// Customise the dock: the panel over a dock in edit mode. Sections to add on the left, the look on the right; the
// dock itself takes the dragging and the minus. Escape or Done closes. By keyboard: the first stop is the sections
// of the dock (Tab goes through them, arrows move the one in focus, Delete removes it).
FocusScope {
    id: root
    property real anchorX: 0         // set by the surface owner, not used: the panel follows the dock's edge
    property real anchorY: 0
    property string edge: Dock.position
    readonly property var ghost: ghostItem
    property bool askReset: false
    focus: true
    objectName: "dockCustomise"
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Customise the dock")

    Keys.onEscapePressed: {
        if (ghostItem.section !== "") cancelNew()
        else if (askReset) askReset = false
        else Dock.endEdit()
    }
    Component.onCompleted: { keys.forceActiveFocus(); if (!Theme.reduceMotion) openAnim.start(); else panel.opacity = 1 }
    Connections { target: Dock; function onEditSaid(text) { Dock.announce(panel, text) } }

    // ---- a new section dragged from the list onto the dock ----
    function overDock(p) {
        var o = Dock.stripOrigin(width, height)
        var r = Dock.stripRect
        var x = p.x - o.x, y = p.y - o.y
        return x > -40 && x < r.width + 40 && y > -48 && y < r.height + 48 ? (Dock.vertical ? y : x) : NaN
    }
    function dragNew(section, p) {
        ghostItem.label = section.label
        ghostItem.section = section.id
        ghostItem.x = p.x - ghostItem.width / 2
        ghostItem.y = p.y - ghostItem.height / 2
        var main = overDock(p)
        if (isNaN(main)) Dock.editCancel()
        else Dock.editDragAt(section.id, main)
    }
    function dropNew(p) {
        if (isNaN(overDock(p))) Dock.editCancel()
        else Dock.editDrop()
        ghostItem.section = ""
    }
    function cancelNew() { Dock.editCancel(); ghostItem.section = "" }

    // ---- the dock's sections by keyboard ----
    Item {
        id: keys
        objectName: "dock-sections-keys"
        activeFocusOnTab: true
        readonly property var sections: Dock.editSections
        readonly property int at: {
            for (var i = 0; i < sections.length; ++i) if (sections[i].id === Dock.editFocus) return i
            return -1
        }
        readonly property string spoken: at < 0 ? qsTr("Sections in the dock")
            : qsTr("%1, section %2 of %3").arg(sections[at].label).arg(at + 1).arg(sections.length)
        Accessible.role: Accessible.ListItem
        Accessible.name: spoken
        Accessible.description: qsTr("Arrows move this section, Delete removes it, Tab goes to the next one")
        Accessible.focusable: true
        Accessible.onPressAction: forceActiveFocus()
        function go(i) { Dock.editFocus = sections[i].id; Dock.announce(panel, spoken) }
        onActiveFocusChanged: if (!activeFocus) Dock.editFocus = ""
        // The ring shows once a key is used: a screen opened with the mouse has none.
        Keys.onPressed: (e) => {
            if (sections.length === 0) return
            var ours = [Qt.Key_Left, Qt.Key_Up, Qt.Key_Right, Qt.Key_Down, Qt.Key_Tab, Qt.Key_Delete, Qt.Key_Backspace]
            if (at < 0) { if (ours.indexOf(e.key) >= 0) { go(0); e.accepted = true } return }
            var back = e.key === Qt.Key_Left || e.key === Qt.Key_Up
            if (back || e.key === Qt.Key_Right || e.key === Qt.Key_Down) { Dock.editStep(Dock.editFocus, back ? -1 : 1); e.accepted = true }
            else if (e.key === Qt.Key_Delete || e.key === Qt.Key_Backspace) { Dock.editRemove(Dock.editFocus); e.accepted = true }
            else if (e.key === Qt.Key_Tab && at + 1 < sections.length) { go(at + 1); e.accepted = true }
            else if (e.key === Qt.Key_Backtab && at > 0) { go(at - 1); e.accepted = true }
        }
    }

    Item {
        id: panel
        readonly property bool wide: width >= 720
        // the room the dock takes on its edge: thickness, gap, the badges, and air
        readonly property real clear: (Dock.vertical ? Dock.stripRect.width : Dock.stripRect.height) + (Dock.attached ? 0 : 14) + 50
        readonly property real room: root.height - (Dock.vertical ? 24 : clear + 24)
        width: Math.min(960, root.width - (Dock.vertical ? clear + 24 : 32))
        height: Math.min(content.implicitHeight + 32, room)
        x: root.edge === "left" ? Math.max(clear, (root.width - width) / 2)
         : root.edge === "right" ? Math.min(root.width - clear - width, (root.width - width) / 2)
         : (root.width - width) / 2
        y: root.edge === "bottom" ? root.height - height - clear : (root.height - height) / 2
        opacity: 0
        NumberAnimation { id: openAnim; target: panel; property: "opacity"; from: 0; to: 1; duration: 160; easing.type: Easing.OutCubic }

        // MultiEffect draws its source as well. With real blur that opaque copy would hide the glass, so the mask cuts
        // the panel out and only the shadow around it stays.
        Item {
            id: shadowSource
            anchors.fill: parent
            anchors.margins: -48
            visible: false
            layer.enabled: true
            Rectangle { anchors.fill: parent; anchors.margins: 48; radius: glass.radius; color: Theme.ground }
        }
        MultiEffect {
            anchors.fill: shadowSource
            source: shadowSource
            autoPaddingEnabled: false
            shadowEnabled: true
            shadowColor: Theme.shadow
            shadowOpacity: Theme.variant !== "light" ? 0.45 : 0.28
            shadowBlur: 1.0
            shadowVerticalOffset: 8
            maskEnabled: glass.blurred
            maskSource: shadowSource
            maskInverted: true
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
        }
        Rectangle {
            id: glass
            objectName: "glassPanel"
            readonly property bool blurred: Theme.compositorBlur && Theme.dockSurface === "translucent"
            anchors.fill: parent
            radius: Math.round(28 * Theme.radiusScale)
            color: blurred ? "transparent" : Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, Theme.variant !== "light" ? 0.92 : 0.95)
            gradient: blurred ? blurGrad : null
            Gradient {
                id: blurGrad
                GradientStop { position: 0.0; color: Theme.glassBlurTop }
                GradientStop { position: 1.0; color: Theme.glassBlurBottom }
            }
            border.width: 1
            border.color: blurred ? Theme.glassRimTop : Theme.glassStroke
        }
        Flickable {
            id: scroll
            anchors.fill: parent
            anchors.margins: 16
            contentWidth: width
            contentHeight: content.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height
            // a control reached by Tab is brought into view
            readonly property Item focused: root.Window.activeFocusItem
            onFocusedChanged: {
                if (!focused || !interactive) return
                var p = focused.mapToItem(content, 0, 0)
                if (p.y < contentY) contentY = Math.max(0, p.y)
                else if (p.y + focused.height > contentY + height) contentY = Math.min(contentHeight - height, p.y + focused.height - height)
            }
            Column {
                id: content
                width: scroll.width
                spacing: 12
                Item {
                    width: parent.width
                    height: Math.max(titles.implicitHeight, 34)
                    Column {
                        id: titles
                        width: parent.width - buttons.width - 12
                        Text { text: qsTr("Customise the dock"); color: Theme.text; font.family: Theme.fontStack; font.pixelSize: 19; font.weight: Font.Bold }
                        Text {
                            width: parent.width
                            wrapMode: Text.WordWrap
                            text: root.askReset ? qsTr("Reset the sections and the look to how the dock came? Your pinned apps stay.")
                                                : qsTr("Drag sections in the dock to move them. Drag one from here to add it, or press minus to take it away.")
                            color: root.askReset ? Theme.text : Theme.textSecondary
                            font.family: Theme.fontStack; font.pixelSize: 14
                        }
                    }
                    Row {
                        id: buttons
                        anchors.right: parent.right
                        spacing: 12
                        DockButton {
                            objectName: "dock-undo"
                            visible: Dock.canUndoReset && !root.askReset
                            text: qsTr("Undo"); spoken: qsTr("Undo the reset")
                            onClicked: { Dock.editUndo(); keys.forceActiveFocus() }
                        }
                        DockButton {
                            objectName: "dock-reset"
                            visible: !root.askReset
                            text: qsTr("Reset"); spoken: qsTr("Reset the dock")
                            onClicked: { root.askReset = true; keep.forceActiveFocus() }
                        }
                        DockButton {
                            id: keep
                            objectName: "dock-reset-cancel"
                            visible: root.askReset
                            text: qsTr("Cancel"); spoken: qsTr("Keep the dock as it is")
                            onClicked: { root.askReset = false; keys.forceActiveFocus() }
                        }
                        DockButton {
                            objectName: "dock-reset-confirm"
                            visible: root.askReset
                            text: qsTr("Reset the dock")
                            onClicked: { root.askReset = false; Dock.editReset(); keys.forceActiveFocus() }
                        }
                        DockButton {
                            objectName: "dock-done"
                            visible: !root.askReset
                            primary: true
                            text: qsTr("Done")
                            onClicked: Dock.endEdit()
                        }
                    }
                }
                Grid {
                    width: parent.width
                    columns: panel.wide ? 2 : 1
                    spacing: 20
                    DockAddList { width: panel.wide ? (parent.width - 20) * 1.15 / 2.15 : parent.width; host: root }
                    DockLook { width: panel.wide ? (parent.width - 20) / 2.15 : parent.width }
                }
            }
        }
    }

    // what is in the hand while a new section is dragged
    Rectangle {
        id: ghostItem
        property string section
        property string label
        visible: section !== ""
        width: name.implicitWidth + 56
        height: 40
        radius: 20
        color: Theme.surface
        border.width: 1
        border.color: Theme.accent
        DockSectionGlyph { x: 14; anchors.verticalCenter: parent.verticalCenter; section: ghostItem.section }
        Text { id: name; x: 40; anchors.verticalCenter: parent.verticalCenter; text: ghostItem.label; color: Theme.text; font.family: Theme.fontStack; font.pixelSize: 14 }
    }
}
