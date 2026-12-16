// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Ambient compact window mode (460 x (56 + 104 * cards)): one row per graphics card,
// memory bar, single-line lane sentence, and mini step dots. Click any card to expand.
Item {
    id: root
    required property var engine
    signal expandRequested()

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Thin ambient header
        Item {
            Layout.fillWidth: true
            implicitHeight: 48

            RowLayout {
                anchors { fill: parent; leftMargin: Look.space4; rightMargin: Look.space3 }
                spacing: Look.space2

                Rectangle {
                    width: 8; height: 8; radius: 4
                    color: root.engine.live ? Look.live : Look.textTertiary
                    SequentialAnimation on opacity {
                        running: root.engine.live && root.engine.activeCount > 0 && Look.pulse > 0
                        loops: Animation.Infinite
                        NumberAnimation { from: 1.0; to: 0.45; duration: Look.pulse / 2; easing.type: Easing.InOutSine }
                        NumberAnimation { from: 0.45; to: 1.0; duration: Look.pulse / 2; easing.type: Easing.InOutSine }
                    }
                }

                TaosText {
                    text: qsTr("taOStask")
                    font.pixelSize: Look.title
                    font.weight: Font.DemiBold
                    color: Look.text
                }

                Chip {
                    visible: root.engine.sampleMode
                    text: qsTr("Sample data")
                    tone: "neutral"
                }

                Item { Layout.fillWidth: true }

                TaosButton {
                    variant: "ghost"
                    compact: true
                    glyph: "maximize"
                    text: qsTr("Expand")
                    accessibleName: qsTr("Expand to full view")
                    onClicked: root.expandRequested()
                }
            }

            Rectangle {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: 1
                color: Look.hairline
            }
        }

        // Compact lane list
        Flickable {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: listCol.implicitHeight + Look.space3 * 2
            clip: true

            ColumnLayout {
                id: listCol
                anchors { left: parent.left; right: parent.right; margins: Look.space3 }
                y: Look.space3
                spacing: Look.space2

                EmptyState {
                    visible: root.engine.deviceCount === 0
                    Layout.fillWidth: true
                    glyph: "cpu"
                    title: qsTr("No graphics card found")
                    detail: qsTr("No usable graphics card detected.")
                }

                Repeater {
                    model: root.engine.lanes
                    delegate: GlassPanel {
                        required property var modelData
                        Layout.fillWidth: true
                        implicitHeight: 92
                        radius: Look.radiusControl
                        opacity: modelData.connected !== false ? 1.0 : 0.58

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.expandRequested()
                        }

                        // Left status rule
                        Rectangle {
                            anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 1 }
                            width: 3
                            radius: 2
                            color: modelData.hasProblem ? Look.danger : (modelData.hasActive ? Look.accent : "transparent")
                        }

                        ColumnLayout {
                            anchors { fill: parent; margins: Look.space3; leftMargin: Look.space3 + 4 }
                            spacing: Look.space2

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Look.space2
                                TaosText {
                                    text: modelData.shortName || modelData.name || ""
                                    font.pixelSize: Look.bodyLarge
                                    font.weight: Font.DemiBold
                                    color: Look.text
                                    elide: Text.ElideRight
                                }
                                Chip {
                                    visible: (modelData.waitingCount || 0) > 0
                                    text: qsTr("%1 waiting").arg(modelData.waitingCount || 0)
                                    tone: "neutral"
                                }
                                Item { Layout.fillWidth: true }
                                TaosText {
                                    text: modelData.memoryLine || ""
                                    font.pixelSize: Look.small
                                    color: Look.textSecondary
                                    tabular: true
                                }
                            }

                            VramMeter {
                                Layout.fillWidth: true
                                implicitHeight: 8
                                totalMb: modelData.totalMb || 0
                                residentMb: modelData.residentMb || 0
                                taskMb: modelData.taskMb || 0
                                reservedMb: modelData.reservedMb || 0
                                otherMb: modelData.otherMb || 0
                                known: modelData.connected !== false && modelData.memoryKnown !== false
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Look.space2
                                TaosText {
                                    Layout.fillWidth: true
                                    text: modelData.laneSentence || ""
                                    font.pixelSize: Look.small
                                    color: modelData.hasActive ? Look.text : Look.textSecondary
                                    elide: Text.ElideRight
                                    tabular: true
                                }

                                // Mini step dots when a job is active
                                Row {
                                    visible: modelData.hasActive === true
                                    spacing: 4
                                    Repeater {
                                        model: (modelData.activeJob && modelData.activeJob.steps) ? modelData.activeJob.steps : []
                                        delegate: Rectangle {
                                            required property var modelData
                                            width: 7; height: 7; radius: 3.5
                                            color: modelData.state === "done" ? Look.success
                                                 : modelData.state === "active" ? Look.accent
                                                 : modelData.state === "failed" ? Look.danger
                                                 : modelData.state === "problem" ? Look.warning
                                                 : Look.tint(Look.text, 0.16)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
