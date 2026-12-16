// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Compact raised tile describing what lives on a graphics card (or "Nothing loaded").
Rectangle {
    id: root
    property var residents: []
    property bool phone: false

    implicitHeight: contentCol.implicitHeight + Look.space3 * 2
    implicitWidth: 260
    radius: Look.radiusControl
    color: Look.raised
    border.width: 1
    border.color: Look.hairline

    ColumnLayout {
        id: contentCol
        anchors { fill: parent; margins: Look.space3 }
        spacing: Look.space2

        TaosText {
            text: qsTr("On this card")
            font.pixelSize: Look.body
            font.weight: Font.DemiBold
            color: Look.textSecondary
        }

        Repeater {
            model: root.residents
            delegate: RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: Look.space2

                Glyph {
                    name: modelData.glyph || "check-circle"
                    size: 16
                    stroke: 1.9
                    color: Look.tone(modelData.tone || "neutral")
                    Layout.alignment: Qt.AlignTop
                    Layout.topMargin: 2
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    TaosText {
                        Layout.fillWidth: true
                        text: modelData.line1 || ""
                        font.pixelSize: root.phone ? Look.bodyMedium : Look.body
                        font.weight: Font.Medium
                        color: Look.text
                        wrapMode: Text.Wrap
                    }
                    TaosText {
                        visible: (modelData.line2 || "") !== ""
                        Layout.fillWidth: true
                        text: modelData.line2 || ""
                        font.pixelSize: root.phone ? Look.body : Look.small
                        color: Look.textSecondary
                        tabular: true
                        wrapMode: Text.Wrap
                    }
                }
            }
        }

        ColumnLayout {
            visible: !root.residents || root.residents.length === 0
            Layout.fillWidth: true
            spacing: 2
            TaosText {
                text: qsTr("Nothing loaded")
                font.pixelSize: root.phone ? Look.bodyMedium : Look.body
                font.weight: Font.Medium
                color: Look.text
            }
            TaosText {
                text: qsTr("The next task loads what it needs.")
                font.pixelSize: root.phone ? Look.body : Look.small
                color: Look.textSecondary
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Item { Layout.fillHeight: true }
    }
}
