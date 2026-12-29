// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// Page 3: "Offline model"
// On-device model control (GET/PUT /api/system/offline-model, POST .../accept-licence).
Rectangle {
    id: root
    objectName: "offlineModelPage"
    property var engine
    readonly property bool compact: Look.isCompact(Window.width)
    readonly property bool starting: engine.state === "starting" || engine.state === "downloading"
    property bool showDetails: false

    color: Look.ground

    Flickable {
        id: scroll
        objectName: "offlineScroll"
        anchors.fill: parent
        contentHeight: column.implicitHeight + (root.compact ? 2 * Look.space4 : 72)
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        C.ScrollBar.vertical: TaosScrollBar {}

        ColumnLayout {
            id: column
            x: Math.round((scroll.width - width) / 2)
            y: root.compact ? Look.space4 : 36
            width: Math.min(700, scroll.width - 2 * (root.compact ? Look.space4 : Look.space5))
            spacing: 18

            TaosText {
                text: qsTr("Offline model")
                font.pixelSize: Look.pageTitle
                font.weight: Font.Bold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }

            // Loading state
            ColumnLayout {
                objectName: "offlineLoading"
                Layout.fillWidth: true
                visible: !root.engine.loaded && root.engine.errorMessage === ""
                spacing: Look.space2
                Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 84; radius: Look.radiusRow }
            }

            // Error card with optional expandable details
            NoteCard {
                objectName: "offlineError"
                Layout.fillWidth: true
                visible: root.engine.errorMessage !== ""
                tone: "danger"
                glyph: "alert"
                title: root.engine.errorMessage
                detail: root.showDetails ? root.engine.errorDetails : ""
                buttonText: root.engine.errorDetails !== ""
                    ? (root.showDetails ? qsTr("Hide details") : qsTr("Show details"))
                    : qsTr("Try again")
                onPressed: {
                    if (root.engine.errorDetails !== "")
                        root.showDetails = !root.showDetails
                    else
                        root.engine.refresh()
                }
            }

            // Unavailable on this device
            EmptyState {
                objectName: "offlineUnavailable"
                Layout.fillWidth: true
                visible: root.engine.loaded && !root.engine.available
                glyph: "cpu"
                title: qsTr("Offline model not available")
                detail: qsTr("The offline model is not available on %1.").arg(root.engine.controllerName)
            }

            // Member read-only notice
            NoteCard {
                objectName: "offlineReadOnly"
                Layout.fillWidth: true
                visible: root.engine.loaded && root.engine.available && !root.engine.admin
                glyph: "lock"
                title: qsTr("An administrator can change this")
            }

            // Main toggle card
            CardGroup {
                objectName: "offlineMainCard"
                visible: root.engine.loaded && root.engine.available
                CardRow {
                    first: true
                    title: qsTr("Offline model")
                    detail: [
                        root.engine.modelName ? qsTr("%1, runs on %2 with no network.").arg(root.engine.modelName, root.engine.controllerName) : "",
                        root.engine.licenceNote,
                        root.engine.performanceNote
                    ].filter(function(x) { return x && x.length > 0 }).join(" ")
                    TaosSwitch {
                        id: offlineSwitch
                        objectName: "offlineSwitch"
                        visible: root.engine.admin
                        enabled: !root.engine.busy && !root.starting && !root.engine.needsLicence
                        label: qsTr("Offline model")
                        checked: root.engine.enabled
                        onFlipped: function(on) {
                            root.engine.setEnabled(on)
                            checked = Qt.binding(function() { return root.engine.enabled })
                        }
                    }
                }
            }

            // Licence acceptance gate (blocks switch until accepted by human admin)
            CardGroup {
                objectName: "offlineLicenceCard"
                visible: root.engine.loaded && root.engine.available && root.engine.needsLicence
                CardRow {
                    first: true
                    title: qsTr("Licence: %1").arg(
                        root.engine.licence + (root.engine.licenceVersion ? (" " + root.engine.licenceVersion) : "")
                    )
                    detail: qsTr("You need to accept this licence before the model is downloaded and turned on. Only you can accept it, not an agent.")
                    PillButton {
                        objectName: "acceptLicenceBtn"
                        visible: root.engine.admin
                        enabled: !root.engine.busy
                        variant: "primary"
                        text: qsTr("Accept licence")
                        onClicked: root.engine.acceptLicence()
                    }
                }
            }

            // Starting / downloading progress
            CardGroup {
                objectName: "offlineProgressCard"
                visible: root.engine.loaded && root.engine.available && root.starting
                Item {
                    Layout.fillWidth: true
                    implicitHeight: progCol.implicitHeight + 24
                    ColumnLayout {
                        id: progCol
                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 14 }
                        spacing: 8
                        TaosText {
                            objectName: "offlineProgressLabel"
                            Layout.fillWidth: true
                            text: root.engine.state === "downloading"
                                ? (root.engine.progress >= 0
                                    ? qsTr("Downloading the model... %1%").arg(root.engine.progress)
                                    : (root.engine.sizeLabel !== ""
                                        ? qsTr("Downloading the model (about %1)...").arg(root.engine.sizeLabel)
                                        : qsTr("Downloading the model...")))
                                : qsTr("Starting the model...")
                            font.pixelSize: Look.body
                            color: Look.textSecondary
                        }
                        ProgressTrack {
                            Layout.fillWidth: true
                            value: root.engine.progress >= 0 ? root.engine.progress / 100.0 : 0
                            indeterminate: root.engine.progress < 0
                        }
                    }
                }
            }

            // Runtime status text
            TaosText {
                objectName: "offlineStatusText"
                visible: root.engine.loaded && root.engine.available && !root.starting
                text: root.engine.modelRunning ? qsTr("Running and healthy.") : qsTr("Stopped.")
                font.pixelSize: Look.small
                color: root.engine.modelRunning ? Look.success : Look.textTertiary
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
        }
    }
}
