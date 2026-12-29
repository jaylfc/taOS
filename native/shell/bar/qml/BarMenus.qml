// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The focused window's part of the bar: the app's name (bold, with its own small menu) and the titles of its
// menus. Titles that do not fit fold into one ">>" menu.
Item {
    id: menus
    property string appName: ""
    property string outputName: ""
    property real available: 360
    readonly property var menu: typeof AppMenu !== "undefined" ? AppMenu : null
    readonly property var titles: menu ? menu.titles : []
    readonly property int pad: 9
    // How many titles fit beside the name, keeping room for ">>" when some do not.
    readonly property int fit: {
        let used = nameItem.width
        const widths = titles.map(t => Math.ceil(metrics.advanceWidth(t)) + 2 * pad)
        if (widths.reduce((a, b) => a + b, used) <= available) return widths.length
        used += metrics.advanceWidth("\u00bb") + 2 * pad
        let n = 0
        while (n < widths.length && used + widths[n] <= available) used += widths[n++]
        return n
    }
    width: row.width
    clip: true
    Accessible.role: Accessible.MenuBar
    Accessible.name: qsTr("Menus of %1").arg(appName)
    FontMetrics { id: metrics; font.family: Theme.fontStack; font.pixelSize: Theme.fontSize }

    function rects() {
        const out = []
        function add(item, index) {
            if (item.visible) out.push({ index: index, x: item.mapToItem(null, 0, 0).x, width: item.width })
        }
        if (menu && menu.hasAppMenu) add(nameItem, -1)
        for (let i = 0; i < repeater.count; ++i) add(repeater.itemAt(i), i)
        add(more, -2)
        return out
    }
    function open(index) {
        if (menu && menu.hasAppMenu) MenuHost.openApp(outputName, rects(), index, fit)
    }

    component Title: Item {
        id: title
        property alias label: text.text
        property bool bold: false
        property bool interactive: true
        signal activated()
        width: text.width + 2 * menus.pad
        height: parent.height
        activeFocusOnTab: interactive
        Accessible.role: interactive ? Accessible.MenuItem : Accessible.StaticText
        Accessible.name: text.text
        Accessible.onPressAction: if (interactive) activated()
        Keys.onReturnPressed: activated()
        Keys.onSpacePressed: activated()
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width
            height: Math.min(parent.height - 8, 28)
            radius: Math.round(8 * Theme.radiusScale)
            color: !title.interactive ? "transparent" : area.containsMouse || title.activeFocus ? Theme.hover : "transparent"
        }
        Text {
            id: text
            anchors.centerIn: parent
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: Theme.text
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize
            font.weight: title.bold ? Font.DemiBold : Font.Normal
            renderType: Text.NativeRendering
        }
        MouseArea { id: area; anchors.fill: parent; enabled: title.interactive; hoverEnabled: true; onClicked: title.activated() }
    }

    Row {
        id: row
        height: parent.height
        Title {
            id: nameItem
            objectName: "appNameItem"
            visible: menus.appName.length > 0
            bold: true
            label: menus.appName
            interactive: menus.menu !== null && menus.menu.hasAppMenu
            onActivated: menus.open(-1)
        }
        Repeater {
            id: repeater
            model: menus.titles
            Title {
                required property string modelData
                required property int index
                objectName: "menuTitle_" + index
                visible: index < menus.fit
                label: modelData
                onActivated: menus.open(index)
            }
        }
        Title {
            id: more
            objectName: "menuTitleMore"
            visible: menus.fit < menus.titles.length
            label: "\u00bb"
            Accessible.name: qsTr("More menus")
            onActivated: menus.open(-2)
        }
    }
    // A taOS window's F10 or tapped Alt, or the session key: the first menu of the screen the window is on.
    Connections {
        target: menus.menu
        ignoreUnknownSignals: true
        function onFocusMenuRequested() {
            if (menus.menu.output === menus.outputName || menus.menu.output === "")
                menus.open(menus.titles.length > 0 ? 0 : -1)
        }
    }
}
