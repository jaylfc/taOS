// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Reusable colour picker for an agent or a group. Uses only the 10 fixed
// colour names supported by the controller, plus None ("").
FormSheet {
    id: root
    title: qsTr("Colour")
    boxName: "colourSheet"
    boxWidth: 380

    property string heading: qsTr("Choose colour")
    property string currentColour: ""
    readonly property bool touch: Look.phoneRoom(parent ? parent.width : 0) || Look.isCompact(parent ? parent.width : 0)
    signal picked(string colour)

    readonly property var colours: [
        { key: "red", name: qsTr("Red") },
        { key: "orange", name: qsTr("Orange") },
        { key: "yellow", name: qsTr("Yellow") },
        { key: "green", name: qsTr("Green") },
        { key: "teal", name: qsTr("Teal") },
        { key: "blue", name: qsTr("Blue") },
        { key: "purple", name: qsTr("Purple") },
        { key: "pink", name: qsTr("Pink") },
        { key: "brown", name: qsTr("Brown") },
        { key: "grey", name: qsTr("Grey") }
    ]

    function moveFocus(idx, delta) {
        const next = (idx + delta + colours.length) % colours.length
        const item = swatchRepeater.itemAt(next)
        if (item)
            item.forceActiveFocus(Qt.TabFocusReason)
    }

    onOpened: {
        let idx = 0
        for (let i = 0; i < colours.length; i++) {
            if (colours[i].key === currentColour) {
                idx = i
                break
            }
        }
        const item = swatchRepeater.itemAt(idx)
        if (item)
            item.forceActiveFocus(Qt.PopupFocusReason)
    }

    TaosText {
        Layout.fillWidth: true
        text: root.heading
        font.pixelSize: Look.heading
        font.weight: Font.Bold
    }

    Flow {
        Layout.fillWidth: true
        spacing: Look.space2
        Repeater {
            id: swatchRepeater
            model: root.colours
            delegate: C.AbstractButton {
                id: swatch
                required property int index
                required property var modelData
                readonly property bool chosen: root.currentColour === modelData.key
                objectName: "colourSwatch_" + modelData.key
                implicitWidth: root.touch ? Look.minHit : 36
                implicitHeight: root.touch ? Look.minHit : 36
                focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.RadioButton
                Accessible.name: modelData.name
                Accessible.checked: chosen
                Accessible.onPressAction: clicked()
                onClicked: { root.picked(modelData.key); root.close() }
                Keys.onLeftPressed: root.moveFocus(index, -1)
                Keys.onRightPressed: root.moveFocus(index, 1)
                background: Item {
                    Rectangle {
                        anchors.centerIn: parent
                        width: root.touch ? 34 : 28
                        height: root.touch ? 34 : 28
                        radius: width / 2
                        color: Look.hue(swatch.modelData.key)
                        border.width: swatch.chosen ? 2 : 0
                        border.color: Look.text
                    }
                    Glyph {
                        anchors.centerIn: parent
                        visible: swatch.chosen
                        name: "check"
                        size: 14
                        stroke: 2.4
                        color: Look.accentText
                    }
                    Rectangle {
                        anchors.fill: parent
                        radius: width / 2
                        color: "transparent"
                        border.width: swatch.visualFocus ? 2 : 0
                        border.color: Look.focusRing
                    }
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        PillButton {
            objectName: "colourNone"
            big: true
            text: qsTr("None")
            variant: root.currentColour === "" ? "tint" : "ghost"
            onClicked: { root.picked(""); root.close() }
        }
        Item { Layout.fillWidth: true }
        PillButton {
            objectName: "colourCancel"
            big: true
            text: qsTr("Cancel")
            onClicked: root.close()
        }
    }
}
