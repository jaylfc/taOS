// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// One machine: name and on or away, then a section for each piece of hardware the
// controller actually sent a figure for. A use the controller did not give is left out.
Item {
    id: root
    required property var machines

    // Reading the list makes this follow each refresh, not only a change of selection.
    readonly property var current: { machines.machines; return machines.machine(machines.selectedId) }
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
                objectName: "machineTitle"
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
                width: parent.width
                visible: root.processor.shown === true
                spacing: Look.space2
                TaosText {
                    objectName: "processorHeading"
                    text: qsTr("Processor")
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                HardwareCard {
                    width: parent.width
                    textName: "processorName"
                    useName: "processorUse"
                    text: root.processor.name || ""
                    meta: root.processor.meta || ""
                    hasUse: root.processor.hasUse === true
                    useText: root.processor.useText || ""
                    use: root.processor.use || 0
                }
            }

            Column {
                objectName: "section_memory"
                width: parent.width
                visible: root.memory.shown === true
                spacing: Look.space2
                TaosText {
                    objectName: "memoryHeading"
                    text: qsTr("Memory")
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                HardwareCard {
                    width: parent.width
                    textName: "memoryText"
                    useName: "memoryUse"
                    text: root.memory.text || ""
                    hasUse: root.memory.hasUse === true
                    useText: root.memory.useText || ""
                    use: root.memory.use || 0
                }
            }

            Column {
                objectName: "section_storage"
                width: parent.width
                visible: root.storage.shown === true
                spacing: Look.space2
                TaosText {
                    objectName: "storageHeading"
                    text: qsTr("Storage")
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                HardwareCard {
                    width: parent.width
                    textName: "storageText"
                    useName: "storageUse"
                    text: root.storage.text || ""
                    hasUse: root.storage.hasUse === true
                    useText: root.storage.useText || ""
                    use: root.storage.use || 0
                }
            }

            Column {
                objectName: "section_graphics"
                width: parent.width
                visible: root.graphics.length > 0
                spacing: Look.space2
                TaosText {
                    objectName: "graphicsHeading"
                    text: qsTr("Graphics")
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                Repeater {
                    model: root.graphics.length
                    delegate: HardwareCard {
                        required property int index
                        readonly property var modelData: root.graphics[index] || ({})
                        width: parent.width
                        textName: "gpu_" + index
                        useName: "gpuUse_" + index
                        text: modelData.name || ""
                        meta: modelData.meta || ""
                        hasUse: modelData.hasUse === true
                        useText: modelData.useText || ""
                        use: modelData.use || 0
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
