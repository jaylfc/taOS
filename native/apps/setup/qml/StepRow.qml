// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Style 1.0

// The step row: the same steps as a horizontal row on phone width (no side rail).
Item {
    id: row
    height: 56
    signal goTo(string page)
    property string activePage

    readonly property var steps: [
        { id: "role", label: qsTr("Machine") },
        { id: "join", label: qsTr("Connect") },
        { id: "account", label: qsTr("Account") }
    ]

    RowLayout {
        anchors { fill: parent; leftMargin: 16; rightMargin: 16 }
        spacing: 6
        Repeater {
            model: row.steps
            delegate: Item {
                required property var modelData
                required property int index
                readonly property bool current: row.activePage === modelData.id
                Layout.fillWidth: true
                height: 36
                Rectangle {
                    anchors.fill: parent
                    radius: 8
                    color: current ? TaosStyle.selection : "transparent"
                }
                RowLayout {
                    anchors.centerIn: parent
                    spacing: 6
                    Rectangle {
                        width: 18; height: 18; radius: 9
                        color: current ? TaosStyle.accent : TaosStyle.track
                        Txt {
                            anchors.centerIn: parent
                            text: String(index + 1)
                            font.pixelSize: 11
                            color: current ? TaosStyle.accentText : TaosStyle.textSecondary
                        }
                    }
                    Txt {
                        text: modelData.label
                        font.pixelSize: TaosStyle.smallSize
                        color: current ? TaosStyle.text : TaosStyle.textSecondary
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: row.goTo(modelData.id)
                }
                Accessible.role: Accessible.Button
                Accessible.name: modelData.label
            }
        }
    }
}