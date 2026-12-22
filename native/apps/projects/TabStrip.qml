// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The project's tabs. On a desktop it is a row under the project title; what does not fit goes into a More menu,
// and the tab on screen always stays in the row. With `pills` (a phone) every tab is a pill in a row that scrolls
// sideways. Left and Right move between tabs.
FocusScope {
    id: root
    required property var registry
    property bool pills: false
    objectName: pills ? "tabPills" : "tabStrip"
    implicitHeight: pills ? 52 : 44
    activeFocusOnTab: true
    Accessible.role: Accessible.PageTabList
    Accessible.name: qsTr("Project tabs")
    Keys.onLeftPressed: registry.step(-1)
    Keys.onRightPressed: registry.step(1)

    readonly property var tabs: registry.tabs
    readonly property string currentId: registry.currentId
    readonly property int moreWidth: Math.max(84, textWidth(qsTr("More")) + 50)   // the word, the arrow, the air
    FontMetrics { id: metrics; font.family: Look.family; font.pixelSize: Look.body; font.weight: Font.DemiBold
                  onFontChanged: Qt.callLater(root.reveal) }
    // advanceWidth() is a method, so a binding does not see the font behind it: reading the font here does
    function textWidth(s) { return metrics.font.pixelSize > 0 ? Math.ceil(metrics.advanceWidth(s)) : 0 }
    function widthOf(t) { return textWidth(t.title) + (pills ? 30 : 28) }
    // the tabs in the row: all of them if they fit, else as many as fit beside More, the current one among them
    readonly property var rowTabs: {
        const list = tabs
        if (pills || list.reduce((sum, t) => sum + widthOf(t) + 2, 0) <= root.width - 32) return list
        const current = list.find(t => t.id === currentId)
        let room = root.width - 32 - moreWidth - (current ? widthOf(current) + 2 : 0)
        const out = []
        for (const t of list) {
            if (t === current) continue
            room -= widthOf(t) + 2
            if (room < 0) break
            out.push(t)
        }
        return list.filter(t => t === current || out.indexOf(t) >= 0)
    }
    readonly property var overflow: tabs.filter(t => rowTabs.indexOf(t) < 0)
    readonly property var overflowIds: overflow.map(t => t.id)

    function reveal() {
        if (!pills) return
        // worked out from the widths, not the row: the row may not have been laid out yet
        const total = tabs.reduce((sum, t) => sum + widthOf(t) + 2, 24)
        let x = 0
        for (const t of tabs) {
            const w = widthOf(t)
            if (t.id === currentId) {
                const left = Math.max(0, x - 12), right = x + w + 36
                if (left < flick.contentX) flick.contentX = left
                else if (right > flick.contentX + flick.width)
                    flick.contentX = Math.max(0, Math.min(right - flick.width, total - flick.width))
                return
            }
            x += w + 2
        }
    }
    onCurrentIdChanged: Qt.callLater(reveal)
    onWidthChanged: Qt.callLater(reveal)
    onTabsChanged: Qt.callLater(reveal)
    onVisibleChanged: Qt.callLater(reveal)

    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.hairline }

    Flickable {
        id: flick
        anchors.fill: parent
        clip: true
        interactive: root.pills && contentWidth > width
        contentWidth: row.implicitWidth + 2 * row.x
        contentHeight: height
        boundsBehavior: Flickable.StopAtBounds
        Row {
            id: row
            x: root.pills ? 12 : 16   // the desktop row starts where the title does
            height: flick.height
            spacing: 2
            Repeater {
                model: root.rowTabs
                delegate: C.AbstractButton {
                    id: tab
                    required property var modelData
                    readonly property bool on: root.currentId === modelData.id
                    objectName: (root.pills ? "pill-" : "tab-") + modelData.id
                    width: root.widthOf(modelData)
                    height: row.height
                    focusPolicy: Qt.NoFocus
                    hoverEnabled: true
                    Accessible.role: Accessible.PageTab
                    Accessible.name: modelData.title
                    Accessible.checkable: true
                    Accessible.checked: on
                    Accessible.onPressAction: clicked()
                    onClicked: root.registry.pick(modelData.id)
                    background: Item {
                        Rectangle {
                            anchors { fill: parent; topMargin: root.pills ? 8 : 7; bottomMargin: root.pills ? 8 : 7 }
                            radius: root.pills ? height / 2 : Look.radiusControl
                            color: tab.on ? Look.selection : tab.down ? Look.pressed : tab.hovered ? Look.hover : "transparent"
                            border.width: root.activeFocus && tab.on ? 2 : 0
                            border.color: Look.focusRing
                            Behavior on color { ColorAnimation { duration: Look.fast } }
                        }
                    }
                    contentItem: TaosText {
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        text: tab.modelData.title
                        font.pixelSize: Look.body
                        font.weight: tab.on ? Font.DemiBold : Font.Medium
                        color: tab.on ? Look.text : Look.textSecondary
                    }
                }
            }
            C.AbstractButton {
                id: more
                objectName: "tabMore"
                visible: root.overflow.length > 0
                width: root.moreWidth
                height: row.height
                focusPolicy: Qt.StrongFocus
                hoverEnabled: true
                Accessible.role: Accessible.ButtonMenu
                Accessible.name: qsTr("More tabs")
                Accessible.onPressAction: clicked()
                // whether the keyboard asked is read now: the menu takes the focus, and the ring with it, as it opens
                onClicked: { if (menu.opened) menu.close(); else { menu.byKeyboard = more.visualFocus; menu.open() } }
                Keys.onReturnPressed: clicked()
                background: Item {
                    Rectangle {
                        anchors { fill: parent; topMargin: 7; bottomMargin: 7 }
                        radius: Look.radiusControl
                        color: more.down || menu.opened ? Look.pressed : more.hovered ? Look.hover : "transparent"
                        border.width: more.visualFocus ? 2 : 0
                        border.color: Look.focusRing
                    }
                }
                contentItem: Item {
                    Row {
                        anchors.centerIn: parent
                        spacing: 4
                        TaosText { text: qsTr("More"); font.pixelSize: Look.body; font.weight: Font.Medium; color: Look.textSecondary }
                        Glyph { anchors.verticalCenter: parent.verticalCenter; name: "chevron-down"; size: 14; stroke: 2 }
                    }
                }
                C.Popup {
                    id: menu
                    property bool byKeyboard: false
                    y: parent.height - 2
                    x: parent.width - width   // opens leftwards: More sits at the end of the row
                    width: 220
                    padding: 6
                    focus: true
                    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutsideParent
                    // opened by keyboard the first entry is picked out; by pointer nothing is, until the arrows move
                    onOpened: {
                        if (menu.byKeyboard) entries.itemAt(0).forceActiveFocus(Qt.TabFocusReason)
                        else column.forceActiveFocus()
                    }
                    function moveTo(i) { entries.itemAt((i + entries.count) % entries.count).forceActiveFocus(Qt.TabFocusReason) }
                    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.fast } }
                    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Look.fast } }
                    background: Rectangle { radius: Look.radius12; color: Look.ground; border.width: 1; border.color: Look.hairline }
                    contentItem: Column {
                        id: column
                        Keys.onDownPressed: menu.moveTo(0)
                        Keys.onUpPressed: menu.moveTo(entries.count - 1)
                        Repeater {
                            id: entries
                            model: root.overflow
                            delegate: C.ItemDelegate {
                                id: entry
                                required property var modelData
                                required property int index
                                objectName: "moreItem-" + modelData.id
                                width: column.width
                                height: 36
                                hoverEnabled: true
                                Accessible.role: Accessible.MenuItem
                                Accessible.name: modelData.title
                                onClicked: { menu.close(); root.registry.pick(modelData.id) }
                                Keys.onReturnPressed: clicked()
                                Keys.onDownPressed: menu.moveTo(index + 1)
                                Keys.onUpPressed: menu.moveTo(index - 1)
                                background: Rectangle {
                                    radius: Look.radiusControl
                                    color: entry.down ? Look.pressed : entry.hovered || entry.visualFocus ? Look.hover : "transparent"
                                    border.width: entry.visualFocus ? 2 : 0
                                    border.color: Look.focusRing
                                }
                                contentItem: RowLayout {
                                    spacing: 10
                                    Glyph { name: entry.modelData.glyph; size: 16; stroke: 1.8 }
                                    TaosText { Layout.fillWidth: true; text: entry.modelData.title; font.pixelSize: Look.body }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
