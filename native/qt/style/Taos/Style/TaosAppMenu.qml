// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as B
import Taos 1.0
import Taos.Style 1.0

// The menus of a taOS app window. Every app gets File, Edit, View, Window and Help from here, without code of
// its own; `extra` adds an app's own menus. While the bar shows them, nothing is drawn here; when it does not
// (no bar, menus switched off, a phone), a "..." button in the title bar opens the same menus in the window.
Item {
    id: root
    property var window: null
    property var control: null                 // the WindowControl of the title bar
    property var extra: []                     // [{id, text, items: [{id, text, shortcut, enabled, reason}]}]
    readonly property bool shownInBar: menuExport.shownInBar
    readonly property var menus: build()
    signal triggered(string id)                // a row of `extra`

    implicitWidth: shownInBar ? 0 : 28
    implicitHeight: 24

    // The last text field the person was in. A menu, in the bar or here, takes the keyboard while it is used, so
    // the live focus item would grey every Edit row; only moving on inside the active window forgets the field.
    property var field: null
    readonly property var focusItem: window ? window.activeFocusItem : null
    function isField(item) { return !!item && typeof item.paste === "function" && typeof item.selectAll === "function" }
    function follow() {
        if (isField(focusItem)) field = focusItem
        else if (focusItem && window.active && !popup.visible && !about.visible) field = null
    }
    onFocusItemChanged: follow()
    Component.onCompleted: follow()
    readonly property bool editing: isField(field)
    readonly property bool writable: editing && !field.readOnly
    readonly property bool selected: editing && !!field.selectedText
    readonly property bool full: !!window && window.visibility === Window.FullScreen

    function row(id, text, shortcut, usable, reason) {
        return { id: id, text: text, shortcut: shortcut, enabled: !!usable, reason: usable ? "" : reason }
    }
    function build() {
        const noField = qsTr("Click into a text field first")
        const locked = qsTr("This text cannot be changed")
        const picked = qsTr("Select some text first")
        const edit = [
            row("edit.undo", qsTr("Undo"), "Ctrl+Z", writable && field.canUndo, editing ? qsTr("Nothing to undo") : noField),
            row("edit.redo", qsTr("Redo"), "Ctrl+Shift+Z", writable && field.canRedo, editing ? qsTr("Nothing to redo") : noField),
            { separator: true },
            row("edit.cut", qsTr("Cut"), "Ctrl+X", writable && selected, !editing ? noField : !writable ? locked : picked),
            row("edit.copy", qsTr("Copy"), "Ctrl+C", selected, editing ? picked : noField),
            row("edit.paste", qsTr("Paste"), "Ctrl+V", writable && field.canPaste,
                !editing ? noField : !writable ? locked : qsTr("The clipboard holds no text")),
            { separator: true },
            row("edit.all", qsTr("Select All"), "Ctrl+A", editing, noField)]
        return [
            { id: "file", text: qsTr("File"), items: [
                row("window.close", qsTr("Close Window"), "", true, "")] },
            { id: "edit", text: qsTr("Edit"), items: edit }]
            .concat(extra, [
            { id: "view", text: qsTr("View"), items: [
                { id: "view.full", text: qsTr("Full Screen"), check: true, checked: full }] },
            { id: "windowMenu", text: qsTr("Window"), items: [
                row("window.minimise", qsTr("Minimise"), "", true, ""),
                row("window.maximise", qsTr("Maximise or Restore"), "", true, "")] },
            { id: "help", text: qsTr("Help"), items: [
                row("help.about", qsTr("About %1").arg(Qt.application.displayName || Qt.application.name), "", true, "")] }])
    }

    function run(id) {
        if (id === "window.close") { if (control) control.close(); else window.close() }
        else if (id === "window.minimise") { if (control) control.minimise(); else window.showMinimized() }
        else if (id === "window.maximise") { if (control) control.toggleFull(); else window.showMaximized() }
        else if (id === "view.full") { if (full) window.showNormal(); else window.showFullScreen() }
        else if (id === "help.about") about.open()
        else if (id.indexOf("edit.") === 0) {
            if (!editing) return
            if (id === "edit.undo") field.undo()
            else if (id === "edit.redo") field.redo()
            else if (id === "edit.cut") field.cut()
            else if (id === "edit.copy") field.copy()
            else if (id === "edit.paste") field.paste()
            else field.selectAll()
        } else root.triggered(id)
    }
    // F10 or a tapped Alt: the bar's first menu, or this button's menu.
    function focusMenu() {
        if (shownInBar) menuExport.focusBar()
        else popup.popup(root, 0, root.height + 4)
    }

    MenuExport {
        id: menuExport
        menus: root.menus
        onTriggered: (id) => root.run(id)
        onMenuKey: root.focusMenu()
        Component.onCompleted: if (root.window) menuExport.watchKeys(root.window)
    }
    onWindowChanged: if (window) menuExport.watchKeys(window)

    Item {
        id: button
        objectName: "windowMenuButton"
        anchors.fill: parent
        visible: !root.shownInBar
        activeFocusOnTab: true
        Accessible.role: Accessible.ButtonMenu
        Accessible.name: qsTr("App menu")
        Accessible.onPressAction: root.focusMenu()
        Keys.onReturnPressed: root.focusMenu()
        Keys.onSpacePressed: root.focusMenu()
        Rectangle {
            anchors.fill: parent
            radius: 6
            color: area.containsMouse ? TaosStyle.selection : "transparent"
            border.width: button.activeFocus ? 2 : 0
            border.color: TaosStyle.focusRing
        }
        Text { anchors.centerIn: parent; text: "\u22ef"; color: TaosStyle.textSecondary; font.pixelSize: TaosStyle.figureSize }
        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; onClicked: root.focusMenu() }
    }

    component Panel: B.Menu {
        id: panel
        padding: 4
        implicitWidth: 240
        background: Rectangle { color: TaosStyle.raised; radius: 8; border.width: 1; border.color: TaosStyle.hairline }
        delegate: Entry {}
    }
    component Entry: B.MenuItem {
        id: entry
        property string shortcutText: ""
        property string reason: ""
        implicitHeight: reason.length > 0 ? 44 : 30
        Accessible.description: reason
        contentItem: Column {
            leftPadding: entry.checkable ? 22 : 8
            Text {
                text: entry.text + (entry.subMenu ? "  \u203a" : "") + (entry.shortcutText ? "    " + entry.shortcutText : "")
                textFormat: Text.PlainText
                color: entry.enabled ? TaosStyle.text : TaosStyle.textTertiary
                font.pixelSize: TaosStyle.bodySize
            }
            Text {
                visible: entry.reason.length > 0
                text: entry.reason
                textFormat: Text.PlainText
                color: TaosStyle.textSecondary
                font.pixelSize: TaosStyle.smallSize
            }
        }
        indicator: Text {
            x: 8
            anchors.verticalCenter: parent.verticalCenter
            visible: entry.checkable && entry.checked
            text: "\u2713"
            color: TaosStyle.text
        }
        arrow: null
        background: Rectangle { radius: 5; color: entry.highlighted ? TaosStyle.selection : "transparent" }
    }

    Panel {
        id: popup
        objectName: "inWindowMenu"
        Instantiator {
            model: root.shownInBar ? [] : root.menus
            delegate: Panel {
                id: sub
                required property var modelData
                title: modelData.text
                Instantiator {
                    model: sub.modelData.items
                    delegate: Entry {
                        required property var modelData
                        visible: !modelData.separator
                        height: visible ? implicitHeight : 0
                        text: modelData.text || ""
                        shortcutText: modelData.shortcut || ""
                        reason: modelData.enabled === false ? (modelData.reason || "") : ""
                        enabled: modelData.enabled !== false
                        checkable: !!modelData.check
                        checked: !!modelData.checked
                        onTriggered: root.run(modelData.id)
                    }
                    onObjectAdded: (i, o) => sub.insertItem(i, o)
                    onObjectRemoved: (i, o) => sub.removeItem(o)
                }
            }
            onObjectAdded: (i, o) => popup.insertMenu(i, o)
            onObjectRemoved: (i, o) => popup.removeMenu(o)
        }
    }

    B.Popup {
        id: about
        parent: B.Overlay.overlay
        anchors.centerIn: parent
        modal: true
        padding: 24
        background: Rectangle { color: TaosStyle.raised; radius: TaosStyle.radius; border.width: 1; border.color: TaosStyle.hairline }
        contentItem: Column {
            spacing: 6
            Accessible.role: Accessible.Dialog
            Accessible.name: qsTr("About")
            Text { text: Qt.application.displayName || Qt.application.name; color: TaosStyle.text; font.pixelSize: TaosStyle.titleSize; font.weight: Font.DemiBold }
            Text { text: qsTr("Version %1").arg(Qt.application.version); color: TaosStyle.textSecondary; font.pixelSize: TaosStyle.bodySize }
            Text { text: qsTr("Part of taOS"); color: TaosStyle.textSecondary; font.pixelSize: TaosStyle.bodySize }
        }
    }
}
