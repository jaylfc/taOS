// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// Message actions overlay (Option A):
// Dimmed backdrop with the pressed message bright above it, quick reaction bar
// directly above the message, and the action menu at the bottom (phone) or
// centred card (desktop). Near the top or for long messages, clamps so the
// reaction bar and the start of the message always stay inside the window.
Item {
    id: root
    required property var engine
    property string messageId: ""
    property string messageContent: ""
    property string messageAuthor: ""
    property bool isOwn: false
    property bool isPinned: false
    property var currentReactions: []
    property real anchorY: -1
    property bool open: false
    property bool narrow: false
    signal focusComposerRequested()

    readonly property bool phone: narrow || Look.phoneRoom(Window.width)
    // Matches mockup (thumbs up, heart, star, check, exclamation); "+" omitted
    // in S2 because there is no full emoji picker yet (no dead button).
    readonly property var quickEmojis: [
        "\uD83D\uDC4D",
        "\u2764\uFE0F",
        "\u2605",
        "\u2713",
        "\u2757"
    ]

    function openFor(model, bubbleItem) {
        if (!model || model.deleted || model.isLocal)
            return
        messageId = model.msgId
        messageContent = model.content
        messageAuthor = model.authorName
        isOwn = model.own
        isPinned = model.pinned
        currentReactions = model.reactions || []
        anchorY = -1
        if (bubbleItem && sheet.parent) {
            const pt = bubbleItem.mapToItem(sheet.parent, 0, 0)
            anchorY = pt.y
        }
        open = true
        sheet.open()
    }

    function hasReacted(emoji) {
        for (let i = 0; i < currentReactions.length; ++i)
            if (currentReactions[i].emoji === emoji && currentReactions[i].reacted)
                return true
        return false
    }

    function runAction(actionId) {
        const id = messageId
        const text = messageContent
        sheet.close()
        if (actionId === "reply") {
            root.engine.startReply(id)
            root.focusComposerRequested()
        } else if (actionId === "copy") {
            root.engine.copyText(text)
        } else if (actionId === "edit") {
            root.engine.startEdit(id)
            root.focusComposerRequested()
        } else if (actionId === "pin") {
            root.engine.togglePin(id)
        } else if (actionId === "unread") {
            root.engine.markUnreadFrom(id)
        } else if (actionId === "delete") {
            deleteConfirm.open()
        }
    }

    C.Popup {
        id: sheet
        objectName: "messageActionSheet"
        parent: C.Overlay.overlay
        modal: true
        focus: true
        dim: true
        closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
        x: 0
        y: 0
        width: parent ? parent.width : (root.phone ? 393 : 1000)
        height: parent ? parent.height : (root.phone ? 873 : 680)
        padding: 0
        background: Item {}
        onClosed: root.open = false
        C.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.52) }

        // Clicking empty dimmed backdrop closes the overlay
        MouseArea {
            anchors.fill: parent
            onClicked: sheet.close()
        }

        readonly property real padX: root.phone ? 12 : Math.max(16, Math.round((width - 340) / 2))
        readonly property real colW: root.phone ? Math.max(240, width - 24) : Math.min(340, width - 32)
        readonly property real barH: root.phone ? 56 : 48
        readonly property real cardY: root.phone
            ? Math.max(barH + 96, height - actionCard.height - 16)
            : Math.max(barH + 96, Math.round((height + previewBubble.height) / 2) - 20)
        readonly property real maxPreviewH: Math.max(56, cardY - barH - 34)
        readonly property real naturalPreviewH: Math.min(maxPreviewH, Math.max(48, previewText.implicitHeight + 24))
        readonly property real desiredPreviewY: root.anchorY >= 0
            ? root.anchorY
            : (cardY - naturalPreviewH - 14)
        readonly property real minPreviewY: 12 + barH + 10
        readonly property real maxPreviewY: Math.max(minPreviewY, cardY - naturalPreviewH - 12)
        readonly property real previewY: Math.max(minPreviewY, Math.min(maxPreviewY, desiredPreviewY))
        readonly property real barY: Math.max(12, previewY - barH - 10)

        // Quick emoji reactions bar directly above the bright message bubble
        Rectangle {
            id: reactionBar
            objectName: "quickReactionBar"
            x: sheet.padX
            y: sheet.barY
            width: sheet.colW
            height: sheet.barH
            radius: height / 2
            color: Look.raised
            border.width: 1
            border.color: Look.hairline

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 8
                anchors.rightMargin: 8
                spacing: 4
                Repeater {
                    model: root.quickEmojis
                    delegate: C.AbstractButton {
                        id: emojiBtn
                        objectName: "quickReaction_" + index
                        required property string modelData
                        required property int index
                        readonly property bool active: root.hasReacted(modelData)
                        Layout.fillWidth: true
                        Layout.minimumWidth: root.phone ? Look.minHit : 36
                        Layout.preferredWidth: root.phone ? Look.minHit : 36
                        Layout.minimumHeight: root.phone ? Look.minHit : 36
                        Layout.preferredHeight: root.phone ? Look.minHit : 36
                        implicitWidth: root.phone ? Look.minHit : 36
                        implicitHeight: root.phone ? Look.minHit : 36
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.role: Accessible.Button
                        Accessible.name: qsTr("React %1").arg(modelData)
                        onClicked: {
                            const id = root.messageId
                            const em = modelData
                            sheet.close()
                            root.engine.toggleReaction(id, em)
                        }
                        background: Rectangle {
                            radius: height / 2
                            color: emojiBtn.active
                                ? Look.tint(Look.accent, 0.22)
                                : (emojiBtn.hovered ? Look.hover : "transparent")
                            border.width: emojiBtn.visualFocus ? 2 : (emojiBtn.active ? 1 : 0)
                            border.color: emojiBtn.visualFocus ? Look.focusRing : Look.accent
                        }
                        contentItem: TaosText {
                            text: emojiBtn.modelData
                            font.pixelSize: root.phone ? 20 : 17
                            color: Look.text
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
            }
        }

        // Bright pressed message bubble above the dimmed backdrop
        Rectangle {
            id: previewBubble
            objectName: "actionPreviewBubble"
            readonly property real bubbleW: Math.min(sheet.colW, Math.max(120, previewText.implicitWidth + 32))
            x: root.isOwn ? (sheet.padX + sheet.colW - bubbleW) : sheet.padX
            y: sheet.previewY
            width: bubbleW
            height: sheet.naturalPreviewH
            radius: 20
            color: root.isOwn ? Look.accent : Look.card
            border.width: root.isOwn ? 0 : 1
            border.color: Look.hairline
            clip: true

            TaosText {
                id: previewText
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 12
                anchors.leftMargin: 15
                anchors.rightMargin: 15
                width: sheet.colW - 30
                text: root.messageContent
                font.pixelSize: Look.bodyLarge
                color: root.isOwn ? Look.accentText : Look.text
                wrapMode: Text.Wrap
                elide: Text.ElideRight
                maximumLineCount: Math.max(1, Math.floor((sheet.maxPreviewH - 24) / 22))
            }
        }

        // Action menu at the bottom
        Rectangle {
            id: actionCard
            objectName: "messageActionCard"
            x: sheet.padX
            y: sheet.cardY
            width: sheet.colW
            implicitHeight: actionCol.implicitHeight + 12
            height: implicitHeight
            radius: 16
            color: Look.raised
            border.width: 1
            border.color: Look.hairline

            Column {
                id: actionCol
                x: 6
                y: 6
                width: parent.width - 12
                spacing: 2

                Repeater {
                    model: {
                        const items = [
                            { id: "reply", label: qsTr("Reply"), icon: "reply", danger: false },
                            { id: "copy", label: qsTr("Copy"), icon: "copy", danger: false }
                        ]
                        if (root.isOwn)
                            items.push({ id: "edit", label: qsTr("Edit message"), icon: "edit", danger: false })
                        items.push({
                            id: "pin",
                            label: root.isPinned ? qsTr("Unpin message") : qsTr("Pin message"),
                            icon: "pin",
                            danger: false
                        })
                        items.push({
                            id: "unread",
                            label: qsTr("Mark unread from here"),
                            icon: "unread",
                            danger: false
                        })
                        if (root.isOwn)
                            items.push({ id: "delete", label: qsTr("Delete message"), icon: "trash", danger: true })
                        return items
                    }
                    delegate: C.AbstractButton {
                        id: actBtn
                        objectName: "msgAction_" + modelData.id
                        required property var modelData
                        width: actionCol.width
                        implicitHeight: root.phone ? Math.max(Look.minHit, 48) : 38
                        height: implicitHeight
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.role: Accessible.MenuItem
                        Accessible.name: modelData.label
                        onClicked: root.runAction(modelData.id)
                        background: Rectangle {
                            radius: 10
                            color: actBtn.down ? Look.pressed : (actBtn.hovered ? Look.hover : "transparent")
                            border.width: actBtn.visualFocus ? 2 : 0
                            border.color: Look.focusRing
                        }
                        contentItem: RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 12
                            spacing: 12
                            MIcon {
                                name: actBtn.modelData.icon
                                size: 16
                                color: actBtn.modelData.danger ? Look.danger : Look.textSecondary
                            }
                            TaosText {
                                Layout.fillWidth: true
                                text: actBtn.modelData.label
                                font.pixelSize: Look.bodyLarge
                                color: actBtn.modelData.danger ? Look.danger : Look.text
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }
        }
    }

    ConfirmSheet {
        id: deleteConfirm
        objectName: "deleteMessageConfirm"
        parent: C.Overlay.overlay
        title: qsTr("Delete message")
        detail: qsTr("Delete this message? Its text will be replaced with \u201cMessage deleted\u201d in this conversation.")
        confirmText: qsTr("Delete message")
        destructive: true
        onAccepted: {
            root.engine.deleteMessage(root.messageId)
            close()
        }
    }
}
