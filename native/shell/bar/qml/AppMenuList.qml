// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// One panel of menu rows: label, tick or dot, shortcut, submenu arrow, separators, and for a row that cannot
// be used its reason. Text from applications is drawn as plain text only.
Item {
    id: list
    property var rows: []
    property int level: 0
    property int openRow: -1          // the row whose submenu is open
    property real maxHeight: 600
    signal entered(int index)         // the pointer or the keyboard is on a row
    signal triggered(int index)

    readonly property int padding: 6
    readonly property bool hasChecks: rows.some(r => !!r.check)
    readonly property real textLeft: hasChecks ? 28 : 12
    width: Math.max(220, Math.min(360, widest + textLeft + 24))
    height: Math.min(maxHeight, column.implicitHeight + 2 * padding)
    property real widest: 0

    function focusRow(i) {
        const item = repeater.itemAt(i)
        if (item && !item.separator) item.forceActiveFocus()
    }
    function step(from, delta) {
        const n = rows.length
        for (let k = 1; k <= n; ++k) {
            const i = ((from + delta * k) % n + n) % n
            if (!rows[i].separator) return i
        }
        return -1
    }
    function cursor() {
        for (let i = 0; i < repeater.count; ++i)
            if (repeater.itemAt(i).activeFocus) return i
        return -1
    }
    function rowY(i) { const item = repeater.itemAt(i); return item ? item.y - flick.contentY + padding : 0 }

    Accessible.role: Accessible.PopupMenu
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
    MenuPanel { anchors.fill: parent; radius: Math.round(12 * Theme.radiusScale) }
    ScrollPanel {
        id: flick
        anchors.fill: parent
        anchors.margins: list.padding
        contentHeight: column.implicitHeight
        Column {
            id: column
            width: flick.width
            Repeater {
                id: repeater
                model: list.rows
                delegate: Item {
                    id: row
                    required property var modelData
                    required property int index
                    readonly property bool separator: modelData.separator === true
                    readonly property bool usable: !separator && modelData.enabled !== false
                    readonly property string reason: !separator && !usable ? (modelData.reason || "") : ""
                    objectName: separator ? "menuSeparator" : "menuRow_" + modelData.id
                    width: column.width
                    height: separator ? 9 : Math.max(Math.round(Theme.fontSize * 2.3), labels.implicitHeight + 8)
                    Accessible.role: separator ? Accessible.Separator
                                   : modelData.check === "radio" ? Accessible.RadioButton
                                   : modelData.check ? Accessible.CheckBox : Accessible.MenuItem
                    Accessible.name: separator ? "" : modelData.text
                    Accessible.description: [separator || usable ? "" : qsTr("unavailable"), reason, modelData.shortcut || "", modelData.submenu ? qsTr("submenu") : ""]
                                                .filter(s => s).join(", ")
                    Accessible.checkable: !!modelData.check
                    Accessible.checked: modelData.checked === true
                    Accessible.onPressAction: if (usable) list.triggered(index)
                    onActiveFocusChanged: if (activeFocus) list.entered(index)

                    Rectangle {
                        visible: row.separator
                        anchors.verticalCenter: parent.verticalCenter
                        x: 6
                        width: parent.width - 12
                        height: 1
                        color: Theme.hairline
                    }
                    Rectangle {
                        anchors.fill: parent
                        visible: !row.separator && (row.activeFocus || list.openRow === row.index)
                        radius: Math.round(8 * Theme.radiusScale)
                        color: Theme.hover
                    }
                    CheckGlyph {
                        visible: !row.separator && row.modelData.checked === true && row.modelData.check !== "radio"
                        x: 8
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Rectangle {
                        visible: !row.separator && row.modelData.checked === true && row.modelData.check === "radio"
                        x: 12
                        width: 6
                        height: 6
                        radius: 3
                        color: Theme.text
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Column {
                        id: labels
                        visible: !row.separator
                        x: list.textLeft
                        width: row.width - x - side.width - 16
                        anchors.verticalCenter: parent.verticalCenter
                        Text {
                            width: parent.width
                            text: row.separator ? "" : row.modelData.text
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: row.usable ? Theme.text : Theme.textTertiary
                            font.family: Theme.fontStack
                            font.pixelSize: Theme.fontSize
                            renderType: Text.NativeRendering
                            onImplicitWidthChanged: list.widest = Math.max(list.widest, implicitWidth + side.width)
                            Component.onCompleted: list.widest = Math.max(list.widest, implicitWidth + side.width)
                        }
                        Text {
                            visible: row.reason.length > 0
                            width: parent.width
                            text: row.reason
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            color: Theme.textSecondary
                            font.family: Theme.fontStack
                            font.pixelSize: Math.round(Theme.fontSize * 0.85)
                            renderType: Text.NativeRendering
                        }
                    }
                    Text {
                        id: side
                        anchors.right: parent.right
                        anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        width: text.length ? implicitWidth + 16 : 0
                        horizontalAlignment: Text.AlignRight
                        text: row.separator ? "" : row.modelData.submenu ? "\u203a" : (row.modelData.shortcut || "")
                        textFormat: Text.PlainText
                        color: Theme.textSecondary
                        font.family: Theme.fontStack
                        font.pixelSize: Theme.fontSize
                        renderType: Text.NativeRendering
                    }
                    MouseArea {
                        anchors.fill: parent
                        enabled: !row.separator
                        hoverEnabled: true
                        onEntered: row.forceActiveFocus()
                        onClicked: if (row.usable) list.triggered(row.index)
                    }
                }
            }
        }
    }
}
