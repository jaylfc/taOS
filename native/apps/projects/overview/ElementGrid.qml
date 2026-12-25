// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

Item {
    objectName: "elementGrid"
    property bool ready: false
    property var context: null
    signal elementChosen(string id)

    implicitHeight: 0
    visible: false

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Look.space4
        spacing: Look.space3

        TaosText {
            text: context?.project?.name ?? qsTr("Elements")
            color: Look.text
            font.pixelSize: Look.title
            Layout.fillWidth: true
        }

        if (context?.project?.elements?.length > 0) {
            GridLayout {
                id: grid
                objectName: "elementsGrid"
                columns: context.narrow || context.mid ? 1 : 2
                columnSpacing: Look.space3
                rowSpacing: Look.space3

                Repeater {
                    model: context.project.elements
                    delegate: Item {
                        objectName: "elementCard"
                        implicitWidth: context.narrow || context.mid ? 150 : 140
                        implicitHeight: 92

                        TaosText {
                            text: name
                            color: Look.text
                            font.pixelSize: Look.cardTitle
                            Layout.alignment: Qt.AlignHCenter
                            wrapMode: Text.Wrap
                        }

                        TaosText {
                            text: kindLabel
                            color: Look.textSecondary
                            font.pixelSize: Look.small
                            Layout.alignment: Qt.AlignHCenter
                        }

                        TaosText {
                            text: owner.isEmpty() ? qsTr("nobody") : owner
                            color: Look.textSecondary
                            font.pixelSize: Look.small
                            Layout.alignment: Qt.AlignHCenter
                        }

                        MouseArea {
                            anchors.fill: parent
                            onClicked: {
                                elementChosen(id)
                            }
                        }
                    }
                }
            }
        } else {
            TaosText {
                objectName: "noElements"
                text: qsTr("No elements yet.\nAdd one to get started.")
                color: Look.textSecondary
                font.pixelSize: Look.body
                Layout.alignment: Qt.AlignHCenter
                wrapMode: Text.Wrap
                Text.styleColor: Look.textSecondary
            }
        }
    }
}