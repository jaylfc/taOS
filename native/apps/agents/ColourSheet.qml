// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Reusable colour picker for an agent or a group. Uses the shared ColourSwatches
// (10 fixed colour names supported by the controller) plus None ("").
FormSheet {
    id: root
    title: qsTr("Colour")
    boxName: "colourSheet"
    boxWidth: 380

    property string heading: qsTr("Choose colour")
    property string currentColour: ""
    readonly property bool touch: Look.phoneRoom(parent ? parent.width : 0) || Look.isCompact(parent ? parent.width : 0)
    signal picked(string colour)

    onOpened: swatches.focusColour(currentColour)

    TaosText {
        Layout.fillWidth: true
        text: root.heading
        font.pixelSize: Look.heading
        font.weight: Font.Bold
    }

    ColourSwatches {
        id: swatches
        Layout.fillWidth: true
        selectedColour: root.currentColour
        objectNamePrefix: "colourSwatch_"
        touch: root.touch
        swatchSize: root.touch ? Look.minHit : 36
        dotSize: root.touch ? 34 : 28
        showCheck: true
        onPicked: (c) => { root.picked(c); root.close() }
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
