// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0

// One history row: level glyph, title, source, time, message that expands on tap
Item {
    id: root

    readonly property var modelData: data
    readonly property bool unread: !modelData.read

    readonly property string levelName: ["success", "warning", "error"].indexOf(modelData.level) >= 0 ? modelData.level : "info"

    signal tappedExpand()

    width: parent ? parent.width : 400
    height: body.implicitHeight + 24

    GlassPanel {
        id: card
        x: 12
        width: parent.width - 24
        height: body.implicitHeight + 24
        radius: 12
        color: Look.card

        ColumnLayout {
            id: body
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
            spacing: 6

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                // Level glyph
                Rectangle {
                    Layout.maximumWidth: 30
                    Layout.alignment: Qt.AlignVCenter
                    width: 24; height: 24; radius: 6
                    color: Look.tint(root.levelName, 0.16)
                    Glyph {
                        anchors.centerIn: parent; size: 13
                        name: root.levelName === "success" ? "check"
                            : root.levelName === "warning" || root.levelName === "error" ? "alert" : "info"
                        color: Look.tone(root.levelName)
                    }
                }

                // Title and meta
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    TaosText {
                        text: root.modelData.title
                        font.pixelSize: Look.bodyLarge
                        font.weight: root.unread ? Font.DemiBold : Font.Medium
                        color: root.unread ? Look.text : Look.textSecondary
                        elide: Text.ElideRight
                        fallbackWidth: parent ? parent.width - 44 : 200
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 3
                        TaosText { text: Format.relativeTime(root.modelData.timestamp, Format.tick)
                                   font.pixelSize: Look.caption; color: Look.textTertiary }
                        TaosText { text: "·"; font.pixelSize: Look.caption; color: Look.textTertiary }
                        TaosText { text: root.modelData.source; font.pixelSize: Look.caption; color: Look.textTertiary }
                    }
                }
            }

            // Message line - shown when expanded
            RowLayout {
                id: messageRow
                Layout.fillWidth: true
                spacing: 3
                visible: root.expanded
                TaosText {
                    text: root.modelData.message
                    font.pixelSize: Look.caption
                    color: Look.textTertiary
                    wrapMode: Text.Wrap
                    elide: Text.ElideRight
                }
                TaosText { text: "·"; font.pixelSize: Look.caption; color: Look.textTertiary }
            }

            // Tap area - the entire row header acts as expand/collapse
            TaosButton {
                id: expandBtn
                Layout.fillWidth: true
                Layout.minimumHeight: 32
                variant: "ghost"
                text: qsTr("View full message")
                visible: root.modelData.message.length > 0 && !root.expanded
                onClicked: root.tappedExpand()
                accessibleName: qsTr("Expand/collapse message")
            }
        }
    }
}