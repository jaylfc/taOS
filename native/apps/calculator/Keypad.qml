// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The twenty keys. `pressed` gives the engine's letter for a key; the words are what a screen reader says.
GridLayout {
    id: root
    objectName: "keypad"
    signal pressed(string key)
    columns: 4
    rowSpacing: Look.space2
    columnSpacing: Look.space2
    uniformCellWidths: true
    uniformCellHeights: true

    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("Keypad")

    Repeater {
        model: [
            ["key_clear", "C", "C", qsTr("Clear"), "function"],
            ["key_neg", "N", "\u00b1", qsTr("Plus or minus"), "function"],
            ["key_pct", "%", "%", qsTr("Percent"), "function"],
            ["key_div", "/", "\u00f7", qsTr("Divide"), "operator"],
            ["key_7", "7", "7", "7", "digit"],
            ["key_8", "8", "8", "8", "digit"],
            ["key_9", "9", "9", "9", "digit"],
            ["key_mul", "*", "\u00d7", qsTr("Multiply"), "operator"],
            ["key_4", "4", "4", "4", "digit"],
            ["key_5", "5", "5", "5", "digit"],
            ["key_6", "6", "6", "6", "digit"],
            ["key_sub", "-", "\u2212", qsTr("Subtract"), "operator"],
            ["key_1", "1", "1", "1", "digit"],
            ["key_2", "2", "2", "2", "digit"],
            ["key_3", "3", "3", "3", "digit"],
            ["key_add", "+", "+", qsTr("Add"), "operator"],
            ["key_0", "0", "0", "0", "digit"],
            ["key_dot", ".", ".", qsTr("Decimal point"), "digit"],
            ["key_back", "B", "\u232b", qsTr("Delete last"), "function"],
            ["key_eq", "=", "=", qsTr("Equals"), "equals"]
        ]
        delegate: Key {
            required property var modelData
            objectName: modelData[0]
            text: modelData[2]
            accessibleName: modelData[3]
            kind: modelData[4]
            Layout.fillWidth: true
            Layout.fillHeight: true
            onClicked: root.pressed(modelData[1])
        }
    }
}
