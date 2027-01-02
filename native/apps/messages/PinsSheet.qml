// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Pinned messages sheet: lists pins loaded from GET /api/chat/channels/{id}/pins.
// Clicking a row jumps to that message; Unpin calls togglePin and refreshes the list.
C.Popup {
    id: sheet
    objectName: "pinsSheet"
    property var engine: null
    readonly property bool phone: Look.phoneRoom(parent ? parent.width : 0) || Look.isCompact(parent ? parent.width : 0)
    signal jumpRequested(string messageId)

    modal: true
    focus: true
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    parent: C.Overlay.overlay
    width: phone ? (parent ? parent.width : 393) : Math.min(440, (parent ? parent.width : 600) - 32)
    height: Math.min(460, Math.max(220, (parent ? parent.height : 600) * 0.65))
    x: parent ? Math.round((parent.width - width) / 2) : 0
    y: parent ? (phone ? parent.height - height : Math.round((parent.height - height) / 2)) : 0
    padding: 16

    background: Rectangle {
        radius: Look.radiusCard
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
    }

    C.Overlay.modal: Rectangle { color: Look.scrim }

    contentItem: ColumnLayout {
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            TaosText {
                Layout.fillWidth: true
                text: qsTr("Pinned messages")
                font.pixelSize: Look.title
                font.weight: Font.Bold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            RoundButton {
                objectName: "pinsCloseBtn"
                glyph: "x"
                size: sheet.phone ? Look.minHit : 32
                accessibleName: qsTr("Close pinned messages")
                onClicked: sheet.close()
            }
        }

        TaosText {
            visible: sheet.engine && sheet.engine.pinsLoading
            Layout.fillWidth: true
            text: qsTr("Loading pinned messages...")
            color: Look.textSecondary
            font.pixelSize: Look.line
        }

        EmptyState {
            objectName: "pinsEmptyState"
            visible: sheet.engine && !sheet.engine.pinsLoading && sheet.engine.channelPins.length === 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            glyph: "pin"
            title: qsTr("No pinned messages")
            detail: qsTr("Pin an important message from its menu to find it here.")
        }

        ListView {
            id: pinList
            objectName: "pinsList"
            visible: sheet.engine && !sheet.engine.pinsLoading && sheet.engine.channelPins.length > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 8
            model: sheet.engine ? sheet.engine.channelPins : []
            delegate: Rectangle {
                required property var modelData
                width: pinList.width
                implicitHeight: pinRow.implicitHeight + 16
                radius: Look.radiusControl
                color: Look.card
                border.width: 1
                border.color: Look.hairline

                RowLayout {
                    id: pinRow
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 8

                    C.AbstractButton {
                        id: jumpArea
                        objectName: "pinRow_" + modelData.id
                        Layout.fillWidth: true
                        implicitHeight: col.implicitHeight
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.role: Accessible.Button
                        Accessible.name: qsTr("Jump to pinned message from %1: %2").arg(modelData.authorName).arg(modelData.content)
                        onClicked: {
                            sheet.jumpRequested(modelData.id)
                            sheet.close()
                        }
                        background: Item {}
                        contentItem: Column {
                            id: col
                            spacing: 2
                            TaosText {
                                width: jumpArea.width
                                text: modelData.authorName
                                font.pixelSize: Look.small
                                font.weight: Font.DemiBold
                                color: Look.textSecondary
                                elide: Text.ElideRight
                            }
                            TaosText {
                                width: jumpArea.width
                                text: modelData.content
                                font.pixelSize: Look.line
                                wrapMode: Text.Wrap
                                maximumLineCount: 2
                                elide: Text.ElideRight
                            }
                        }
                    }

                    RoundButton {
                        objectName: "unpinBtn_" + modelData.id
                        glyph: "pin"
                        size: sheet.phone ? Look.minHit : 30
                        accessibleName: qsTr("Unpin message")
                        onClicked: {
                            if (sheet.engine) {
                                sheet.engine.togglePin(modelData.id)
                                sheet.engine.loadChannelPins(sheet.engine.selectedId)
                            }
                        }
                    }
                }
            }
        }
    }
}
