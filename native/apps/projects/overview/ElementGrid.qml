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

        Repeater {
            model: context?.project?.elements || []
            delegate: Item {
                objectName: "elementCard"
                implicitWidth: context.narrow || context.mid ? 150 : 140
                implicitHeight: 92

                TaosText {
                    text: model.name
                    color: Look.text
                    font.pixelSize: Look.cardTitle
                    Layout.alignment: Qt.AlignHCenter
                    wrapMode: Text.Wrap
                }

                TaosText {
                    text: model.label
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                    Layout.alignment: Qt.AlignHCenter
                }

                TaosText {
                    text: model.assigneeId.isEmpty() ? qsTr("nobody") : model.assigneeId
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                    Layout.alignment: Qt.AlignHCenter
                }

                TaosText {
                    text: model.openTasks > -1 ? QString::number(model.openTasks) : qsTr("?")
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                    Layout.alignment: Qt.AlignHCenter
                }

                TaosText {
                    text: model.totalTasks > -1 ? QString::number(model.totalTasks) : qsTr("?")
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                    Layout.alignment: Qt.AlignHCenter
                }

                TaosText {
                    text: model.lastUpdated.isEmpty() ? qsTr("") : qsTr("Updated %1").arg(model.lastUpdated)
                    color: Look.textSecondary
                    font.pixelSize: Look.small
                    Layout.alignment: Qt.AlignHCenter
                }

                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        elementChosen(model.id)
                    }
                }
            }
        }

        TaosText {
            objectName: "noElements"
            visible: context?.project?.elements?.length === 0 && context?.project?.elements !== null
            text: qsTr("No elements yet.\nAdd one to get started.")
            color: Look.textSecondary
            font.pixelSize: Look.body
            Layout.alignment: Qt.AlignHCenter
            wrapMode: Text.Wrap
            Text.styleColor: Look.textSecondary
        }
    }
}