// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Newest-first plain-language activity feed (Section 4.7), optionally collapsible under lanes.
GlassPanel {
    id: root
    property var entries: []
    property bool fillHeight: false
    property bool collapsible: false
    property bool collapsed: false

    implicitHeight: fillHeight ? 400 : (col.implicitHeight + Look.space3 * 2)
    implicitWidth: 360
    radius: Look.radiusCard

    ColumnLayout {
        id: col
        anchors { fill: parent; margins: Look.space3; leftMargin: Look.space4; rightMargin: Look.space4 }
        spacing: root.collapsed ? 0 : Look.space3

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2

            TaosText {
                text: qsTr("Activity")
                font.pixelSize: Look.cardTitle
                font.weight: Font.DemiBold
                color: Look.text
            }
            Chip {
                visible: root.entries && root.entries.length > 0
                text: String(root.entries ? root.entries.length : 0)
                tone: "neutral"
            }
            Item { Layout.fillWidth: true }
            TaosText {
                visible: !root.collapsed && root.entries && root.entries.length > 0
                text: qsTr("Newest first")
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
            TaosButton {
                visible: root.collapsible
                variant: "ghost"
                compact: true
                glyph: root.collapsed ? "chevron-down" : "chevron-up"
                text: root.collapsed ? qsTr("Show") : qsTr("Hide")
                accessibleName: root.collapsed ? qsTr("Show activity") : qsTr("Hide activity")
                onClicked: root.collapsed = !root.collapsed
            }
        }

        TaosText {
            visible: !root.collapsed && (!root.entries || root.entries.length === 0)
            text: qsTr("Activity will appear here as tasks run.")
            font.pixelSize: Look.body
            color: Look.textSecondary
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        Flickable {
            visible: !root.collapsed && root.entries && root.entries.length > 0
            Layout.fillWidth: true
            Layout.fillHeight: root.fillHeight
            implicitHeight: root.fillHeight ? 300 : Math.min(240, feedCol.implicitHeight)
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
