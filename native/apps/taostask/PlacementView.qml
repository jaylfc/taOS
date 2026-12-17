// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Placement view (Section 4.5): lists engines/apps/models from the API and embeds
// the shared Taos.Apps PlacementEditor.
Item {
    id: root
    required property var engine
    property bool phone: false

    property int selectedIndex: 0
    property bool phoneSheetOpen: false

    readonly property var items: engine.placements || []
    readonly property var selectedItem: (items.length > 0 && selectedIndex >= 0 && selectedIndex < items.length)
                                        ? items[selectedIndex] : null

    onItemsChanged: {
        if (selectedIndex >= items.length) selectedIndex = 0
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: Look.space3

        StatusBanner {
            Layout.fillWidth: true
            text: !root.engine.viewerIsAdmin ? qsTr("Only an admin can change where things run.") : ""
            tone: "neutral"
            glyph: "lock"
        }

        EmptyState {
            visible: root.items.length === 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            glyph: "grid"
            title: qsTr("No placement items yet")
            detail: qsTr("Engines, apps, and models that can use graphics cards will appear here.")
        }

        RowLayout {
            visible: root.items.length > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Look.space4

            // Subject list
            Flickable {
                Layout.preferredWidth: root.phone ? parent.width : 280
                Layout.fillWidth: root.phone
                Layout.fillHeight: true
                contentHeight: listCol.implicitHeight + Look.space4
                clip: true

                GlassPanel {
                    width: parent.width
                    implicitHeight: listCol.implicitHeight + Look.space2 * 2
                    radius: Look.radiusCard

                    ColumnLayout {
                        id: listCol
                        anchors { fill: parent; margins: Look.space2 }
                        spacing: 2

                        Repeater {
                            model: root.items
                            delegate: Rectangle {
                                required property var modelData
                                required property int index
                                readonly property bool active: index === root.selectedIndex
                                Layout.fillWidth: true
                                implicitHeight: root.phone ? 56 : 50
                                radius: Look.radiusControl
                                color: active && !root.phone ? Look.selection : (ma.containsMouse ? Look.hover : "transparent")
                                Behavior on color { ColorAnimation { duration: Look.fast } }

                                MouseArea {
                                    id: ma
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        root.selectedIndex = index
                                        root.engine.clearSaveError()
                                        if (root.phone) root.phoneSheetOpen = true
                                    }
                                }

                                RowLayout {
                                    anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space3 }
                                    spacing: Look.space2
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 2
                                        TaosText {
                                            Layout.fillWidth: true
                                            text: modelData.name || modelData.id || ""
                                            font.pixelSize: Look.bodyMedium
                                            font.weight: Font.Medium
                                            color: Look.text
                                            elide: Text.ElideRight
                                        }
                                        TaosText {
                                            Layout.fillWidth: true
                                            text: modelData.subtitle || qsTr("Any card")
                                            font.pixelSize: root.phone ? Look.body : Look.small
                                            color: Look.textSecondary
                                            elide: Text.ElideRight
                                        }
                                    }
                                    Chip {
                                        text: modelData.kind === "model" ? qsTr("Model")
                                            : modelData.kind === "app" ? qsTr("App") : qsTr("Engine")
                                        tone: "neutral"
                                    }
                                    Glyph { visible: root.phone; name: "chevron-right"; size: 14; color: Look.textSecondary }
                                }
                            }
                        }
                    }
                }
            }

            // Right-hand shared PlacementEditor (desktop)
            Flickable {
                visible: !root.phone && root.selectedItem !== null
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentHeight: editorCard.implicitHeight + Look.space4
                clip: true

                GlassPanel {
                    id: editorCard
                    width: Math.min(parent.width, 560)
                    implicitHeight: editorCol.implicitHeight + Look.space4 * 2
                    radius: Look.radiusCard

                    ColumnLayout {
                        id: editorCol
                        anchors { fill: parent; margins: Look.space4 }
                        spacing: Look.space3

                        TaosText {
                            text: root.selectedItem ? (root.selectedItem.name || root.selectedItem.id) : ""
                            font.pixelSize: Look.heading
                            font.weight: Font.DemiBold
                            color: Look.text
                        }

                        PlacementEditor {
                            Layout.fillWidth: true
                            subjectName: root.selectedItem ? (root.selectedItem.name || root.selectedItem.id) : ""
                            subjectKind: root.selectedItem ? (root.selectedItem.kind || "engine") : "engine"
                            devices: root.engine.lanes
                            anyCard: root.selectedItem ? (root.selectedItem.anyCard !== false) : true
                            selectedGpus: root.selectedItem ? (root.selectedItem.gpus || []) : []
                            ramLimitMib: root.selectedItem ? (root.selectedItem.ramLimitMib || -1) : -1
                            readOnly: !root.engine.viewerIsAdmin
                            saveError: root.engine.saveError
                            onSaveRequested: function(anyC, gpus, ramMib) {
                                if (!root.selectedItem) return
                                root.engine.savePlacement(root.selectedItem.kind, root.selectedItem.id, anyC, gpus, ramMib)
                            }
                            onResetRequested: {
                                if (!root.selectedItem) return
                                root.engine.resetPlacement(root.selectedItem.kind, root.selectedItem.id)
                            }
                        }
                    }
                }
            }
        }
    }

    // Phone full-screen PlacementEditor sheet
    Inspector {
        visible: root.phone && root.phoneSheetOpen && root.selectedItem !== null
        anchors.fill: parent
        fullScreen: true
        eyebrow: qsTr("Placement")
        title: root.selectedItem ? (root.selectedItem.name || root.selectedItem.id) : ""
        onCloseRequested: root.phoneSheetOpen = false

        PlacementEditor {
            Layout.fillWidth: true
            subjectName: root.selectedItem ? (root.selectedItem.name || root.selectedItem.id) : ""
            subjectKind: root.selectedItem ? (root.selectedItem.kind || "engine") : "engine"
            devices: root.engine.lanes
            anyCard: root.selectedItem ? (root.selectedItem.anyCard !== false) : true
            selectedGpus: root.selectedItem ? (root.selectedItem.gpus || []) : []
            ramLimitMib: root.selectedItem ? (root.selectedItem.ramLimitMib || -1) : -1
            readOnly: !root.engine.viewerIsAdmin
            saveError: root.engine.saveError
            onSaveRequested: function(anyC, gpus, ramMib) {
                if (!root.selectedItem) return
                root.engine.savePlacement(root.selectedItem.kind, root.selectedItem.id, anyC, gpus, ramMib)
                root.phoneSheetOpen = false
            }
            onResetRequested: {
                if (!root.selectedItem) return
                root.engine.resetPlacement(root.selectedItem.kind, root.selectedItem.id)
                root.phoneSheetOpen = false
            }
        }
    }
}
