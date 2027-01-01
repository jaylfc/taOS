// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// Message actions overlay: quick reaction bar above + action menu below.
// Phone (Option A): iMessage-style dimmed overlay with reaction pill bar and bottom sheet.
// Desktop: compact card popup with the same reactions and actions.
// Delete own message opens ConfirmSheet explaining soft-delete tombstone behaviour.
Item {
    id: root
    required property var engine
    property string messageId: ""
    property string messageContent: ""
    property string messageAuthor: ""
    property bool isOwn: false
    property bool isPinned: false
    property var currentReactions: []
    property bool open: false
    property bool narrow: false
    signal focusComposerRequested()

    readonly property bool phone: narrow || Look.phoneRoom(Window.width)
    readonly property var quickEmojis: [
        "\uD83D\uDC4D",
        "\u2764\uFE0F",
        "\uD83D\uDE02",
        "\uD83D\uDE2E",
        "\uD83D\uDE22",
        "\uD83D\uDC4E"
    ]

    function openFor(model) {
        if (!model || model.deleted || model.isLocal)
            return
        messageId = model.msgId
        messageContent = model.content
        messageAuthor = model.authorName
        isOwn = model.own
        isPinned = model.pinned
        currentReactions = model.reactions || []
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
        x: root.phone ? 12 : Math.round(((parent ? parent.width : 360) - width) / 2)
        y: root.phone ? Math.max(16, (parent ? parent.height : 600) - height - 16) : Math.round(((parent ? parent.height : 600) - height) / 2)
        width: root.phone ? Math.max(240, (parent ? parent.width : 393) - 24) : Math.min(340, (parent ? parent.width : 1000) - 32)
        padding: 0
        background: Item {}
        onClosed: root.open = false
        C.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.42) }

        Column {
            width: sheet.width
            spacing: 10

            // Quick emoji reactions bar above the action menu
            Rectangle {
                id: reactionBar
                objectName: "quickReactionBar"
                width: parent.width
                height: root.phone ? 56 : 48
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
                                font.pixelSize: root.phone ? 22 : 18
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                        }
                    }
                }
            }

            // Action menu below
            Rectangle {
                id: actionCard
                objectName: "messageActionCard"
                width: parent.width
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
