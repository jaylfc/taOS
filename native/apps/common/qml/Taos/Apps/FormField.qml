// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One labelled row of a form: the label above, the control, then either the problem with it or a line of help,
// and under a problem any values that would work instead, as buttons. The problem is announced to a screen
// reader, and carries a mark as well as the colour.
ColumnLayout {
    id: root
    default property alias control: slot.data
    property string label: ""
    property string help: ""
    property string error: ""
    property var suggestions: []
    property string errorName: ""   // objectName of the problem line
    signal picked(string value)
    spacing: Look.space1

    TaosText {
        text: root.label
        font.pixelSize: Look.small
        font.weight: Font.DemiBold
        color: Look.textSecondary
    }
    ColumnLayout { id: slot; Layout.fillWidth: true; spacing: 0 }
    RowLayout {
        visible: root.error !== ""
        Layout.fillWidth: true
        spacing: Look.space2
        Glyph { Layout.alignment: Qt.AlignTop; Layout.topMargin: 1; name: "alert"; size: 14; stroke: 2; color: Look.danger }
        TaosText {
            objectName: root.errorName
            Layout.fillWidth: true
            text: root.error
            wrapMode: Text.WordWrap
            font.pixelSize: Look.small
            color: Look.text
            Accessible.ignored: false
            Accessible.role: Accessible.AlertMessage
            Accessible.name: root.label + ": " + text
        }
    }
    Flow {
        visible: root.error !== "" && root.suggestions.length > 0
        Layout.fillWidth: true
        spacing: Look.space2
        Repeater {
            model: root.suggestions
            delegate: TaosButton {
                required property string modelData
                objectName: "suggestion-" + modelData
                implicitHeight: Look.isCompact(Window.width) ? Look.minHit : 30
                text: modelData
                accessibleName: qsTr("Use %1").arg(modelData)
                onClicked: root.picked(modelData)
            }
        }
    }
    TaosText {
        visible: root.help !== "" && root.error === ""
        Layout.fillWidth: true
        text: root.help
        wrapMode: Text.WordWrap
        font.pixelSize: Look.small
        color: Look.textSecondary
    }
}
