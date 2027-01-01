// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// Shared accessible colour swatch picker for the 10 fixed view colour names.
// Used by ColourSheet, LabelsSheet, and GroupPickerSheet.
Flow {
    id: root
    property string selectedColour: "teal"
    property string objectNamePrefix: "colourSwatch_"
    property bool showNone: false
    property bool touch: Look.phoneRoom(Window.width) || Look.isCompact(Window.width)
    property int swatchSize: touch ? Look.minHit : 28
    property int dotSize: touch ? 32 : 24
    property bool showCheck: false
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

    function focusColour(key) {
        let idx = 0
        for (let i = 0; i < colours.length; i++) {
            if (colours[i].key === key) {
                idx = i
                break
            }
        }
        const item = repeater.itemAt(idx)
        if (item)
            item.forceActiveFocus(Qt.PopupFocusReason)
    }

    function moveFocus(idx, delta) {
        const next = (idx + delta + colours.length) % colours.length
        const item = repeater.itemAt(next)
        if (item)
            item.forceActiveFocus(Qt.TabFocusReason)
    }

    spacing: Look.space2

    Repeater {
        id: repeater
        model: root.colours
        delegate: C.AbstractButton {
            id: swatch
            required property int index
            required property var modelData
            readonly property bool chosen: root.selectedColour === modelData.key
            objectName: root.objectNamePrefix + modelData.key
            implicitWidth: root.swatchSize
            implicitHeight: root.swatchSize
            focusPolicy: Qt.StrongFocus
            Accessible.role: Accessible.RadioButton
            Accessible.name: modelData.name
            Accessible.checked: chosen
            Accessible.onPressAction: clicked()
            onClicked: {
                root.selectedColour = modelData.key
                root.picked(modelData.key)
            }
            Keys.onLeftPressed: root.moveFocus(index, -1)
            Keys.onRightPressed: root.moveFocus(index, 1)
            background: Item {
                Rectangle {
                    anchors.centerIn: parent
                    width: root.dotSize
                    height: root.dotSize
                    radius: width / 2
                    color: Look.hue(swatch.modelData.key)
                    border.width: swatch.chosen ? 2 : 0
                    border.color: Look.text
                }
                Glyph {
                    anchors.centerIn: parent
                    visible: root.showCheck && swatch.chosen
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

    PillButton {
        objectName: root.objectNamePrefix + "none"
        visible: root.showNone
        text: qsTr("None")
        variant: root.selectedColour === "" ? "tint" : "ghost"
        onClicked: {
            root.selectedColour = ""
            root.picked("")
        }
    }
}
