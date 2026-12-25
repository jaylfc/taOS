// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One machine: name and on or away, then a section for each piece of hardware the
// controller actually sent a figure for. A use the controller did not give is left out.
Item {
    id: root
    required property var machines

    readonly property var current: machines.machine(machines.selectedId)
    readonly property bool wide: !Look.isCompact(Window.width)
    readonly property bool listEmpty: machines.loaded && machines.count === 0 && machines.errorText === ""
    readonly property bool listFailed: !machines.loaded && !machines.loading && machines.errorText !== ""
    readonly property var processor: current.processor || {}
    readonly property var memory: current.memory || {}
    readonly property var storage: current.storage || {}
    readonly property var graphics: current.graphics || []
    readonly property bool anyFigure: processor.shown || memory.shown || storage.shown || graphics.length > 0

    // A wide window keeps the message in the main pane. A narrow window shows it in the list.
    Loader {
        z: 2
        anchors.centerIn: parent
        width: Math.min(parent.width - Look.space6 * 2, 420)
        active: root.wide && (root.listEmpty || root.listFailed)
        visible: active
        sourceComponent: root.listEmpty ? emptyFace : errorFace
    }
    Component {
        id: emptyFace
        EmptyState {
            objectName: "emptyMachines"
            width: parent ? parent.width : 0
            glyph: "server"
            title: qsTr("No machines yet")
            detail: qsTr("A machine shows up here after it joins the cluster.")
        }
    }
    Component {
        id: errorFace
        Column {
            width: parent ? parent.width : 0
            spacing: Look.space4
            EmptyState {
                objectName: "loadError"
                width: parent.width
                glyph: root.machines.errorKind === "network" ? "wifi-off" : "alert"
                tone: "warning"
                title: root.machines.errorKind === "network" ? qsTr("Can't reach the controller") : qsTr("The machine list did not load")
                detail: root.machines.errorText
            }
            Item {
                width: parent.width
                height: retry.implicitHeight
                PillButton {
                    id: retry
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: qsTr("Try again")
                    accessibleName: qsTr("Try again")
                    big: true
                    onClicked: root.machines.refresh()
                }
            }
        }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: column.implicitHeight + Look.space6
        flickableDirection: Flickable.VerticalFlick
        boundsBehavior: Flickable.StopAtBounds

        Column {
            id: column
            width: Math.min(flick.width - Look.space5 * 2, Look.readWidth)
            x: Math.max(0, (flick.width - width) / 2)
            spacing: Look.space3
            topPadding: Look.space5

            EmptyState {
                visible: root.machines.selectedId === "" && root.machines.count > 0
                width: parent.width
                glyph: "server"
                title: qsTr("Select a machine")
                detail: qsTr("Choose a machine to see its hardware.")
            }

            TaosText {
                visible: root.machines.selectedId !== "" && root.wide
                width: parent.width
                text: root.current.name || ""
                font.pixelSize: Look.pageTitle
                font.weight: Font.DemiBold
                color: Look.text
                wrapMode: Text.Wrap
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            TaosText {
                visible: root.machines.selectedId !== ""
                text: root.current.presenceWords || ""
                color: Look.textSecondary
                font.pixelSize: Look.body
                wrapMode: Text.Wrap
            }

            Column {
                objectName: "section_processor"
                visible: processor.shown === true
                spacing: Look.space2
                RowLayout {
                    spacing: Look.space2
            TaosText {
                objectName: "processorName"
                text: processor.name || ""
                font.pixelSize: Look.cardTitle
                font.weight: Font.DemiBold
                color: Look.text
                wrapMode: Text.Wrap
            }
                    TaosText {
                        visible: processor.meta !== ""
                        text: processor.meta || ""
                        color: Look.textSecondary
                        font.pixelSize: Look.small
                        wrapMode: Text.Wrap
                    }
                }
                Loader {
                    active: processor.hasUse
                    sourceComponent: RowLayout {
                        spacing: Look.space2
                        TaosText {
                            objectName: "processorUse"
                            text: processor.useText || ""
                            font.pixelSize: Look.line
                            font.weight: Font.DemiBold
                            color: Look.text
                            tabular: true
                        }
                        ProgressTrack {
                            value: processor.use || 0
                        }
                    }
                }
            }

            Column {
                objectName: "section_memory"
                visible: memory.shown === true
                spacing: Look.space2
                RowLayout {
                    spacing: Look.space2
                    TaosText {
                        objectName: "memoryText"
                        text: memory.text || ""
                        font.pixelSize: Look.cardTitle
                        font.weight: Font.DemiBold
                        color: Look.text
                        wrapMode: Text.Wrap
                    }
                }
                Loader {
                    active: memory.hasUse
                    sourceComponent: RowLayout {
                        spacing: Look.space2
                        TaosText {
                            objectName: "memoryUse"
                            text: memory.useText || ""
                            font.pixelSize: Look.line
                            font.weight: Font.DemiBold
                            color: Look.text
                            tabular: true
                        }
                        ProgressTrack {
                            value: memory.use || 0
                        }
                    }
                }
            }

            Column {
                objectName: "section_storage"
                visible: storage.shown === true
                spacing: Look.space2
                RowLayout {
                    spacing: Look.space2
                    TaosText {
                        objectName: "storageText"
                        text: storage.text || ""
                        font.pixelSize: Look.cardTitle
                        font.weight: Font.DemiBold
                        color: Look.text
                        wrapMode: Text.Wrap
                    }
                }
                Loader {
                    active: storage.hasUse
                    sourceComponent: RowLayout {
                        spacing: Look.space2
                        TaosText {
                            objectName: "storageUse"
                            text: storage.useText || ""
                            font.pixelSize: Look.line
                            font.weight: Font.DemiBold
                            color: Look.text
                            tabular: true
                        }
                        ProgressTrack {
                            value: storage.use || 0
                        }
                    }
                }
            }

            Column {
                objectName: "section_graphics"
                visible: graphics.length > 0
                spacing: Look.space2
                Repeater {
                    model: graphics
                    delegate: Column {
                        width: parent.width
                        spacing: Look.space2
                        TaosText {
                            objectName: "gpu_" + index
                            text: modelData.name || ""
                            font.pixelSize: Look.cardTitle
                            font.weight: Font.DemiBold
                            color: Look.text
                            wrapMode: Text.Wrap
                        }
                        TaosText {
                            visible: modelData.meta !== ""
                            text: modelData.meta
                            color: Look.textSecondary
                            font.pixelSize: Look.small
                            wrapMode: Text.Wrap
                        }
                        Loader {
                            active: modelData.hasUse
                            sourceComponent: RowLayout {
                                spacing: Look.space2
                                TaosText {
                                    objectName: "gpuUse_" + index
                                    text: modelData.useText || ""
                                    font.pixelSize: Look.line
                                    font.weight: Font.DemiBold
                                    color: Look.text
                                    tabular: true
                                }
                                ProgressTrack {
                                    value: modelData.use || 0
                                }
                            }
                        }
                    }
                }
            }

            TaosText {
                visible: root.machines.selectedId !== "" && !root.anyFigure
                width: parent.width
                text: qsTr("This machine has not sent its details yet.")
                color: Look.textSecondary
                font.pixelSize: Look.body
                wrapMode: Text.Wrap
            }
        }
    }
}
