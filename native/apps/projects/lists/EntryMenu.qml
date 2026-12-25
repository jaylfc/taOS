// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A status or category menu above the page. One of these serves every row, so a refresh cannot throw away an
// open menu, and the rows are not pushed apart. On a phone it is a bottom sheet with 44 px rows. Up and Down
// move, Return chooses, Escape closes. The mark is the present value, never the translated words.
C.Popup {
    id: root
    parent: C.Overlay.overlay
    property var options: []             // [{value, text}]
    property string heading: ""
    property string currentValue: ""
    property string itemPrefix: ""
    property bool sheet: false
    property int current: 0
    // Where the menu sits on a desktop, in the overlay. Negative means the middle of the page.
    property real anchorX: -1
    property real anchorY: -1
    signal chosen(string value)

    modal: root.sheet
    dim: root.sheet
    focus: true
    padding: 6
    margins: 0
    width: root.sheet && parent ? parent.width : 280
    x: {
        if (root.sheet || !parent)
            return 0
        const mid = Math.max(0, (parent.width - width) / 2)
        if (root.anchorX < 0)
            return mid
        return Math.max(8, Math.min(root.anchorX, parent.width - width - 8))
    }
    y: {
        if (!parent)
            return 0
        if (root.sheet)
            return Math.max(0, parent.height - height)
        const mid = Math.max(Look.space6, (parent.height - height) / 3)
        if (root.anchorY < 0)
            return mid
        return Math.max(8, Math.min(root.anchorY, parent.height - height - 8))
    }
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    C.Overlay.modal: Rectangle { color: Look.scrim }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.fast } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Look.fast } }
    onOpened: {
        let at = 0
        for (let i = 0; i < root.options.length; ++i)
            if (String(root.options[i].value) === String(root.currentValue))
                at = i
        root.current = at
        list.positionViewAtIndex(at, ListView.Contain)
        list.forceActiveFocus()
    }
    // The popup itself is not an item. The background fills it and carries the menu's name.
    background: Rectangle {
        objectName: root.objectName
        radius: root.sheet ? 16 : Look.radiusCard
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
    }

    function pick(index) {
        const o = root.options[index]
        if (!o)
            return
        const value = String(o.value)
        root.close()
        root.chosen(value)
    }

    function move(step) {
        if (root.options.length === 0)
            return
        root.current = Math.max(0, Math.min(root.options.length - 1, root.current + step))
        list.positionViewAtIndex(root.current, ListView.Contain)
    }

    contentItem: ColumnLayout {
        spacing: 2
        TaosText {
            visible: root.heading !== ""
            text: root.heading
            Layout.fillWidth: true
            Layout.leftMargin: Look.space2
            Layout.rightMargin: Look.space2
            Layout.topMargin: Look.space1
            elide: Text.ElideRight
            color: Look.textSecondary
            font.pixelSize: Look.small
            font.weight: Font.DemiBold
        }
        ListView {
            id: list
            Layout.fillWidth: true
            // many categories scroll inside the menu
            implicitHeight: Math.min(contentHeight, root.parent ? root.parent.height * 0.6 : contentHeight)
            interactive: contentHeight > height
            clip: interactive
            boundsBehavior: Flickable.StopAtBounds
            model: root.options
            keyNavigationEnabled: false
            Keys.onUpPressed: root.move(-1)
            Keys.onDownPressed: root.move(1)
            Keys.onReturnPressed: root.pick(root.current)
            Keys.onEnterPressed: root.pick(root.current)
            delegate: C.ItemDelegate {
                id: row
                required property var modelData
                required property int index
                readonly property string itemValue: String(row.modelData.value)
                readonly property bool marked: row.itemValue === String(root.currentValue)
                objectName: root.itemPrefix + (row.itemValue === "" ? "none" : row.itemValue)
                width: list.width
                implicitHeight: root.sheet ? Look.minHit : 36
                height: implicitHeight
                padding: 0
                hoverEnabled: true
                Accessible.role: Accessible.MenuItem
                Accessible.name: row.modelData.text
                onClicked: root.pick(row.index)
                background: Rectangle {
                    radius: Look.radiusControl
                    color: row.down ? Look.pressed : (row.hovered || root.current === row.index) ? Look.hover : "transparent"
                    border.width: root.current === row.index && list.activeFocus ? 2 : 0
                    border.color: Look.focusRing
                }
                contentItem: RowLayout {
                    spacing: Look.space2
                    Item {
                        Layout.leftMargin: Look.space2
                        Layout.preferredWidth: 16
                        Layout.preferredHeight: 16
                        Glyph {
                            anchors.centerIn: parent
                            visible: row.marked
                            name: "check"
                            size: 14
                            stroke: 2.2
                            color: Look.text
                        }
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: row.modelData.text
                        font.pixelSize: Look.body
                        color: Look.text
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }
}
