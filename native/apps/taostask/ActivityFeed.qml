// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Newest-first plain-language activity feed (Section 4.7).
GlassPanel {
    id: root
    property var entries: []
    property bool fillHeight: false

    implicitHeight: fillHeight ? 400 : (col.implicitHeight + Look.space4 * 2)
    implicitWidth: 360
    radius: Look.radiusCard

    ColumnLayout {
        id: col
        anchors { fill: parent; margins: Look.space4 }
        spacing: Look.space3

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            TaosText {
                text: qsTr("Activity")
                font.pixelSize: Look.cardTitle
                font.weight: Font.DemiBold
                color: Look.text
            }
            Item { Layout.fillWidth: true }
            TaosText {
                visible: root.entries && root.entries.length > 0
                text: qsTr("Newest first")
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
        }

        TaosText {
            visible: !root.entries || root.entries.length === 0
            text: qsTr("Activity will appear here as tasks run.")
            font.pixelSize: Look.body
            color: Look.textSecondary
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        Flickable {
            visible: root.entries && root.entries.length > 0
            Layout.fillWidth: true
            Layout.fillHeight: root.fillHeight
            implicitHeight: root.fillHeight ? 300 : Math.min(260, feedCol.implicitHeight)
            contentHeight: feedCol.implicitHeight
            clip: true

            ColumnLayout {
                id: feedCol
                width: parent.width
                spacing: Look.space2

                Repeater {
                    model: root.entries || []
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: Look.space2

                        TaosText {
                            text: modelData.timeText || ""
                            font.pixelSize: Look.small
                            color: Look.textSecondary
                            tabular: true
                            Layout.preferredWidth: 58
                        }

                        Rectangle {
                            width: 6; height: 6; radius: 3
                            color: modelData.tone === "success" ? Look.success
                                 : modelData.tone === "warning" ? Look.warning
                                 : modelData.tone === "danger" ? Look.danger
                                 : Look.textTertiary
                        }

                        TaosText {
                            Layout.fillWidth: true
                            text: modelData.text || ""
                            font.pixelSize: Look.body
                            color: Look.text
                            wrapMode: Text.Wrap
                        }

                        Chip {
                            visible: (modelData.cardName || "") !== ""
                            text: modelData.cardName || ""
                            tone: "neutral"
                        }
                    }
                }
            }
        }
    }
}
