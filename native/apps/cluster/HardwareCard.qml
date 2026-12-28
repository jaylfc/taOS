// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// One piece of hardware: its name, a small line of facts, and how much of it is in use with a bar
// that fills the rest of the row. `textName` and `useName` are the object names of the two texts.
Rectangle {
    id: root
    property string text: ""
    property string meta: ""
    property string useText: ""
    property real use: 0
    property bool hasUse: false
    property string textName: ""
    property string useName: ""

    radius: Look.radiusCard
    color: Look.card
    border.width: 1
    border.color: Look.hairline
    implicitHeight: column.implicitHeight + Look.space3 * 2

    Column {
        id: column
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space3 }
        spacing: Look.space2

        TaosText {
            objectName: root.textName
            width: parent.width
            text: root.text
            font.pixelSize: Look.cardTitle
            font.weight: Font.DemiBold
            color: Look.text
            wrapMode: Text.Wrap
        }
        TaosText {
            visible: root.meta !== ""
            width: parent.width
            text: root.meta
            font.pixelSize: Look.small
            color: Look.textSecondary
            wrapMode: Text.Wrap
        }
        Loader {
            width: parent.width
            active: root.hasUse
            visible: active
            sourceComponent: Item {
                implicitHeight: useLabel.implicitHeight
                TaosText {
                    id: useLabel
                    objectName: root.useName
                    text: qsTr("%1 in use").arg(root.useText)
                    font.pixelSize: Look.line
                    color: Look.text
                    tabular: true
                }
                ProgressTrack {
                    objectName: root.useName + "Bar"
                    anchors {
                        left: useLabel.right; leftMargin: Look.space3
                        right: parent.right; verticalCenter: useLabel.verticalCenter
                    }
                    value: root.use
                }
            }
        }
    }
}
