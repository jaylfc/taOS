// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Style 1.0

// The step rail: the four first-run steps down the left edge on desktop.
Item {
    id: rail
    height: 64
    signal goTo(string page)
    property string activePage

    readonly property var steps: [
        { id: "role", label: qsTr("What is this machine?") },
        { id: "join", label: qsTr("Connect") },
        { id: "account", label: qsTr("Your account") }
    ]

    RowLayout {
        anchors { fill: parent; leftMargin: 24; rightMargin: 24 }
        spacing: 8
        Repeater {
            model: rail.steps
            delegate: Item {
                required property var modelData
                required property int index
                readonly property bool current: rail.activePage === modelData.id
                Layout.fillWidth: true
                height: 40
                Rectangle {
                    anchors.fill: parent
                    radius: 10
                    color: current ? TaosStyle.selection : "transparent"
                    border.width: current ? 1 : 0
                    border.color: TaosStyle.hairline
                }
                RowLayout {
                    anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                    spacing: 10
                    Rectangle {
                        width: 22; height: 22; radius: 11
                        color: current ? TaosStyle.accent : TaosStyle.track
                        Txt {
                            anchors.centerIn: parent
                            text: String(index + 1)
                            font.pixelSize: 12
                            color: current ? TaosStyle.accentText : TaosStyle.textSecondary
                        }
                    }
                    Txt {
                        Layout.fillWidth: true
                        text: modelData.label
                        font.pixelSize: TaosStyle.smallSize
                        color: current ? TaosStyle.text : TaosStyle.textSecondary
                        elide: Text.ElideRight
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: rail.goTo(modelData.id)
                }
                Accessible.role: Accessible.Button
                Accessible.name: modelData.label
            }
        }
    }
}