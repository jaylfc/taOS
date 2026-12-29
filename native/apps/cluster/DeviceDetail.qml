// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One device. Each switch is a right the controller listed, with the web's own words.
// The box shows the controller's answer: while a save is in flight it stays on the previous one.
Item {
    id: root
    required property var devices

    // Reading the list makes this follow each refresh, not only a change of selection.
    readonly property var current: { devices.devices; return devices.device(devices.selectedId) }
    readonly property bool wide: !Look.isCompact(Window.width)
    readonly property bool listEmpty: devices.loaded && devices.count === 0 && devices.errorText === ""
    readonly property bool listFailed: !devices.loaded && !devices.loading && devices.errorText !== ""

    // A wide window keeps the message in the main pane. A narrow window shows it in the list.
    // Created only for that case, so the switches are not laid out beside a hidden overlay.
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
            objectName: "emptyDevices"
            width: parent ? parent.width : 0
            glyph: "radio"
            title: qsTr("No devices yet")
            detail: qsTr("A phone, watch or board shows up here after it is paired.")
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
                glyph: root.devices.errorKind === "network" ? "wifi-off" : "alert"
                tone: "warning"
                title: root.devices.errorKind === "network" ? qsTr("Can't reach the controller") : qsTr("The device list did not load")
                detail: root.devices.errorText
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
                    onClicked: root.devices.refresh()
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
                visible: root.devices.selectedId === "" && root.devices.count > 0
                width: parent.width
                glyph: "radio"
                title: qsTr("Select a device")
                detail: qsTr("Choose a device to see what it may do.")
            }

            TaosText {
                objectName: "detailName"
                visible: root.devices.selectedId !== "" && root.wide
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
                objectName: "detailKind"
                // The list already names the kind while it is on screen. On a narrow window the list is hidden.
                visible: root.devices.selectedId !== "" && !root.wide
                text: root.current.kind || ""
                color: Look.textSecondary
                font.pixelSize: Look.body
            }
            TaosText {
                objectName: "detailSeen"
                visible: root.devices.selectedId !== ""
                text: {
                    const words = (Format.tick, root.devices.seenWords(root.current.lastSeen || 0, Date.now()))
                    if (!words || words === "never")
                        return qsTr("Never seen")
                    return qsTr("Last seen %1").arg(words)
                }
                color: Look.textTertiary
                font.pixelSize: Look.small
            }

            // Column spacing is Look.space3. The extra space puts the title a section apart from the line above it.
            Item {
                visible: root.devices.rightsState === "ready"
                width: parent.width
                height: rightsHeading.implicitHeight + Look.space3
                TaosText {
                    id: rightsHeading
                    objectName: "rightsHeading"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    text: qsTr("What it may do")
                    font.pixelSize: Look.heading
                    font.weight: Font.DemiBold
                    color: Look.text
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
            }

            Column {
                width: parent.width
                spacing: Look.space2
                visible: root.devices.rightsState === "loading"
                objectName: "rightsSkeleton"
                Repeater {
                    model: 4
                    Skeleton { width: parent.width; height: Look.minHit; radius: Look.radiusControl }
                }
            }

            EmptyState {
                objectName: "oldController"
                visible: root.devices.rightsState === "old"
                width: parent.width
                glyph: "info"
                title: qsTr("No switches here")
                detail: root.devices.rightsError
            }
            EmptyState {
                objectName: "blockedDevice"
                visible: root.devices.rightsState === "unavailable"
                width: parent.width
                glyph: "lock"
                title: qsTr("Switches unavailable")
                detail: root.devices.rightsError
            }
            EmptyState {
                objectName: "rightsProblem"
                visible: root.devices.rightsState === "error"
                width: parent.width
                glyph: "alert"
                tone: "warning"
                title: qsTr("The switches did not load")
                detail: root.devices.rightsError
            }

            Rectangle {
                visible: root.devices.rightsState === "ready"
                width: parent.width
                radius: Look.radiusCard
                color: Look.card
                border.width: 1
                border.color: Look.hairline
                implicitHeight: rightsCol.implicitHeight + Look.space4

                Column {
                    id: rightsCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: Look.space3
                    spacing: Look.space2

                    StatusBanner {
                        objectName: "rightsError"
                        width: parent.width
                        text: root.devices.rightsState === "ready" ? root.devices.rightsError : ""
                        tone: "danger"
                        glyph: "alert"
                    }

                    // The model is the count, not the list. A new list of the same length (a save, a
                    // refresh) must not destroy the switches: a caller can still be inside one of them.
                    Repeater {
                        model: root.devices.rightsState === "ready" ? root.devices.rights.length : 0
                        delegate: Column {
                            id: rightRow
                            required property int index
                            readonly property var row: root.devices.rights[index]
                            width: rightsCol.width
                            spacing: Look.space1

                            TaosCheck {
                                id: box
                                objectName: "right_" + rightRow.row.right.replace(/:/g, "-")
                                width: parent.width
                                padding: 0
                                text: rightRow.row.label
                                accessibleName: rightRow.row.label
                                Accessible.description: rightRow.row.hint
                                enabled: !root.devices.busy
                                focusPolicy: Qt.StrongFocus
                                // A fixed reach: reading contentItem here binds the height to itself.
                                implicitHeight: Look.isCompact(Window.width) ? Look.minHit : 36
                                checked: rightRow.row.on
                                property bool restoring: false
                                // toggle() writes `checked` and does not emit toggled. Put the mark back on the
                                // controller's answer before the call returns, then send the change.
                                onCheckedChanged: {
                                    if (restoring || root.devices.busy)
                                        return
                                    const have = rightRow.row.on
                                    if (checked === have)
                                        return
                                    const want = checked
                                    restoring = true
                                    checked = Qt.binding(function() { return rightRow.row.on })
                                    restoring = false
                                    root.devices.setRight(rightRow.row.right, want)
                                }
                                nextCheckState: function() {
                                    if (!root.devices.busy)
                                        root.devices.setRight(rightRow.row.right, !rightRow.row.on)
                                    return rightRow.row.on ? Qt.Checked : Qt.Unchecked
                                }
                            }
                            TaosText {
                                objectName: "saving_" + rightRow.row.right.replace(/:/g, "-")
                                visible: root.devices.busy && root.devices.busyRight === rightRow.row.right
                                text: qsTr("Saving...")
                                color: Look.textSecondary
                                font.pixelSize: Look.small
                                leftPadding: 24
                            }
                            Loader {
                                active: rightRow.row.hint !== ""
                                width: parent.width
                                sourceComponent: TaosText {
                                    width: rightRow.width
                                    wrapMode: Text.Wrap
                                    text: rightRow.row.hint
                                    color: Look.textSecondary
                                    font.pixelSize: Look.small
                                    leftPadding: 24
                                    objectName: "hint_" + rightRow.row.right.replace(/:/g, "-")
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
