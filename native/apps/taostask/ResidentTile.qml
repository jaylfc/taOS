// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Compact raised tile describing what lives on a graphics card (or "Nothing loaded").
Rectangle {
    id: root
    property var residents: []
    property var memoryBreakdown: []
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

        // Per-occupant memory breakdown (explains the VRAM bar segments and fills space cleanly)
        ColumnLayout {
            visible: root.memoryBreakdown && root.memoryBreakdown.length > 0
            Layout.fillWidth: true
            Layout.topMargin: Look.space1
            spacing: 4

            Rectangle {
                Layout.fillWidth: true
                height: 1
                color: Look.hairline
            }

            Repeater {
                model: root.memoryBreakdown || []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Look.space2

                    Rectangle {
                        width: 8; height: 8; radius: 4
                        color: modelData.kind === "resident" ? Look.series1
                             : modelData.kind === "task" ? Look.accent
                             : modelData.kind === "reserved" ? Look.tint(Look.accent, 0.40)
                             : modelData.kind === "other" ? Look.series2
                             : Look.tint(Look.text, 0.16)
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: modelData.label || ""
                        font.pixelSize: root.phone ? Look.body : Look.small
                        color: Look.textSecondary
                        elide: Text.ElideRight
                    }
                    TaosText {
                        text: modelData.gbText || ""
                        font.pixelSize: root.phone ? Look.body : Look.small
                        color: modelData.kind === "free" ? Look.textSecondary : Look.text
                        font.weight: modelData.kind === "free" ? Font.Normal : Font.Medium
                        tabular: true
                    }
                }
            }
        }

        Item { Layout.fillHeight: true }
    }
}
