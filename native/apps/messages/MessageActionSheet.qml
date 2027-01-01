// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// Message actions overlay (Option A):
// - Phone: dimmed full-window modal with the pressed bubble rendered bright
//   above the scrim at its exact x/y (clamped when near top or long), the
//   quick reaction bar directly above it, and a scrollable action sheet at
//   the bottom. The original bubble hides underneath while open.
// - Desktop: compact non-dimming popup menu anchored at the pointer or button,
//   clamped inside the window, with the quick reactions row on top and a
//   scrollable action list below (no preview bubble, no binding loops).
Item {
    id: root
    required property var engine
    property string messageId: ""
    property string messageContent: ""
    property var messageParts: []
    property string messageAuthor: ""
    property bool isOwn: false
    property bool isPinned: false
    property var currentReactions: []
    property real bubbleX: -1
    property real bubbleY: -1
    property real bubbleW: 0
    property real bubbleH: 0
    property real pointerX: -1
    property real pointerY: -1
    property bool open: false
    property bool narrow: false
    signal focusComposerRequested()

    readonly property bool phone: narrow || Look.phoneRoom(Window.width)
    // Matches mockup (thumbs up, heart, star, check, exclamation); "+" omitted
    // in S2 because there is no full emoji picker yet (no dead button).
    readonly property var quickEmojis: [
        { emoji: "\uD83D\uDC4D", tone: "text" },
        { emoji: "\u2764\uFE0F", tone: "danger" },
        { emoji: "\u2605", tone: "warning" },
        { emoji: "\u2713", tone: "ok" },
        { emoji: "\u2757", tone: "accent" }
    ]

    function reactionColor(tone) {
        if (tone === "danger") return Look.danger
        if (tone === "warning") return Look.warning
        if (tone === "ok") return Look.success
        if (tone === "accent") return Look.accent
        return Look.text
    }

    function openFor(model, bubbleItem, anchorItem, localX, localY) {
        if (!model || model.deleted || model.isLocal)
            return
        messageId = model.msgId
        messageContent = model.content
        messageParts = model.parts || []
        messageAuthor = model.authorName
        isOwn = model.own
        isPinned = model.pinned
        currentReactions = model.reactions || []
        bubbleX = -1
        bubbleY = -1
        bubbleW = 0
        bubbleH = 0
        pointerX = -1
        pointerY = -1
        if (bubbleItem && sheet.parent) {
            const pt = bubbleItem.mapToItem(sheet.parent, 0, 0)
            bubbleX = pt.x
            bubbleY = pt.y
            bubbleW = bubbleItem.width
            bubbleH = bubbleItem.height
        }
        const aItem = anchorItem || bubbleItem
        if (aItem && sheet.parent) {
            const px = (typeof localX === "number") ? localX : 0
            const py = (typeof localY === "number") ? localY : 0
            const ap = aItem.mapToItem(sheet.parent, px, py)
            pointerX = ap.x
            pointerY = ap.y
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

    function actionItems() {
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
        dim: root.phone
        closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
        x: 0
        y: 0
        width: parent ? parent.width : (root.phone ? 393 : 1000)
        height: parent ? parent.height : (root.phone ? 873 : 680)
        padding: 0
        background: Item {}
        onClosed: root.open = false
        C.Overlay.modal: Rectangle { color: root.phone ? Qt.rgba(0, 0, 0, 0.52) : "transparent" }

        MouseArea {
            anchors.fill: parent
            onClicked: sheet.close()
        }

        // ---- Phone layout (dimmed + bright preview bubble + reaction bar above + scrollable menu) ----
        readonly property real phonePadX: 12
        readonly property real phoneColW: Math.max(240, width - 24)
        readonly property real phoneBarH: 56
        readonly property real phoneMaxCardH: Math.max(120, Math.min(actionCol.implicitHeight + 12, height - phoneBarH - 96))
        readonly property real phoneCardY: Math.max(phoneBarH + 80, height - phoneMaxCardH - 12)
        readonly property real phoneMaxPreviewH: Math.max(48, phoneCardY - phoneBarH - 32)
        readonly property real phonePreviewW: root.bubbleW > 0
            ? Math.min(phoneColW, root.bubbleW)
            : Math.min(phoneColW, Math.max(120, previewParts.naturalWidth + 30))
        readonly property real phonePreviewH: Math.min(
            phoneMaxPreviewH,
            Math.max(48, previewParts.implicitHeight + 20))
        readonly property real phonePreviewX: root.bubbleX >= 0
            ? Math.max(phonePadX, Math.min(width - phonePadX - phonePreviewW, root.bubbleX))
            : (root.isOwn ? (width - phonePadX - phonePreviewW) : phonePadX)
        readonly property real phoneMinPreviewY: 12 + phoneBarH + 10
        readonly property real phoneMaxPreviewY: Math.max(phoneMinPreviewY, phoneCardY - phonePreviewH - 12)
        readonly property real phoneDesiredY: root.bubbleY >= 0 ? root.bubbleY : phoneMaxPreviewY
        readonly property real phonePreviewY: Math.max(phoneMinPreviewY, Math.min(phoneMaxPreviewY, phoneDesiredY))
        readonly property real phoneBarY: Math.max(12, phonePreviewY - phoneBarH - 10)

        // ---- Desktop layout (compact non-dimming menu at pointer/button, clamped in window) ----
        readonly property real deskMenuW: Math.min(260, Math.max(220, width - 24))
        readonly property real deskBarH: 44
        readonly property real deskNaturalH: deskBarH + 8 + actionCol.implicitHeight + 12
        readonly property real deskMenuH: Math.min(deskNaturalH, Math.max(140, height - 16))
        readonly property real deskMenuX: {
            const px = root.pointerX >= 0 ? root.pointerX : Math.round((width - deskMenuW) / 2)
            return Math.max(8, Math.min(width - deskMenuW - 8, px))
        }
        readonly property real deskMenuY: {
            const py = root.pointerY >= 0 ? root.pointerY : Math.round((height - deskMenuH) / 2)
            return Math.max(8, Math.min(height - deskMenuH - 8, py))
        }

        // Phone: Quick emoji reactions bar directly above the bright message bubble
        Rectangle {
            id: phoneReactionBar
            objectName: root.phone ? "quickReactionBar" : "phoneReactionBarHidden"
            visible: root.phone
            x: sheet.phonePadX
            y: sheet.phoneBarY
            width: sheet.phoneColW
            height: sheet.phoneBarH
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
                        id: pEmojiBtn
                        objectName: root.phone ? ("quickReaction_" + index) : ("hiddenPhoneReaction_" + index)
                        required property var modelData
                        required property int index
                        readonly property bool active: root.hasReacted(modelData.emoji)
                        Layout.fillWidth: true
                        Layout.minimumWidth: Look.minHit
                        Layout.preferredWidth: Look.minHit
                        Layout.minimumHeight: Look.minHit
                        Layout.preferredHeight: Look.minHit
                        implicitWidth: Look.minHit
                        implicitHeight: Look.minHit
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        Accessible.role: Accessible.Button
                        Accessible.name: qsTr("React %1").arg(modelData.emoji)
                        onClicked: {
                            const id = root.messageId
                            const em = modelData.emoji
                            sheet.close()
                            root.engine.toggleReaction(id, em)
                        }
                        background: Rectangle {
                            radius: height / 2
                            color: pEmojiBtn.active
                                ? Look.tint(Look.accent, 0.22)
                                : (pEmojiBtn.hovered ? Look.hover : "transparent")
                            border.width: pEmojiBtn.visualFocus ? 2 : (pEmojiBtn.active ? 1 : 0)
                            border.color: pEmojiBtn.visualFocus ? Look.focusRing : Look.accent
                        }
                        contentItem: TaosText {
                            text: pEmojiBtn.modelData.emoji
                            font.pixelSize: 20
                            color: root.reactionColor(pEmojiBtn.modelData.tone)
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
            }
        }

        // Phone: Bright pressed message bubble above the dimmed backdrop (same MessageParts renderer)
        Rectangle {
            id: previewBubble
            objectName: "actionPreviewBubble"
            visible: root.phone
            x: sheet.phonePreviewX
            y: sheet.phonePreviewY
            width: sheet.phonePreviewW
            height: sheet.phonePreviewH
            radius: 20
            color: root.isOwn ? Look.accent : Look.card
            border.width: root.isOwn ? 0 : 1
            border.color: Look.hairline
            clip: true

            Item {
                anchors.fill: parent
                anchors.leftMargin: 15
                anchors.rightMargin: 15
                anchors.topMargin: 10
                anchors.bottomMargin: 10
                clip: true

                MessageParts {
                    id: previewParts
                    width: parent.width
                    limit: Math.max(40, sheet.phonePreviewW - 30)
                    parts: root.messageParts
                    engine: root.engine
                    hovered: false
                    onAccent: root.isOwn
                    ink: root.isOwn ? Look.accentText : Look.text
                    muteInk: root.isOwn ? Look.tint(Look.accentText, 0.75) : Look.textSecondary
                }
            }
        }

        // Action card: bottom scrollable sheet on phone; compact pointer menu (with reactions row on top) on desktop
        Rectangle {
            id: actionCard
            objectName: "messageActionCard"
            x: root.phone ? sheet.phonePadX : sheet.deskMenuX
            y: root.phone ? sheet.phoneCardY : sheet.deskMenuY
            width: root.phone ? sheet.phoneColW : sheet.deskMenuW
            height: root.phone ? sheet.phoneMaxCardH : sheet.deskMenuH
            radius: root.phone ? 16 : 12
            color: Look.raised
            border.width: 1
            border.color: Look.hairline
            clip: true

            // Desktop-only reactions row at top of compact menu
            Rectangle {
                id: deskReactionBar
                objectName: root.phone ? "deskReactionBarHidden" : "quickReactionBar"
                visible: !root.phone
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: visible ? sheet.deskBarH : 0
                color: "transparent"

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 6
                    anchors.rightMargin: 6
                    spacing: 2
                    Repeater {
                        model: root.quickEmojis
                        delegate: C.AbstractButton {
                            id: dEmojiBtn
                            objectName: root.phone ? ("hiddenDeskReaction_" + index) : ("quickReaction_" + index)
                            required property var modelData
                            required property int index
                            readonly property bool active: root.hasReacted(modelData.emoji)
                            Layout.fillWidth: true
                            Layout.preferredHeight: 34
                            implicitWidth: 34
                            implicitHeight: 34
                            hoverEnabled: true
                            focusPolicy: Qt.StrongFocus
                            Accessible.role: Accessible.Button
                            Accessible.name: qsTr("React %1").arg(modelData.emoji)
                            onClicked: {
                                const id = root.messageId
                                const em = modelData.emoji
                                sheet.close()
                                root.engine.toggleReaction(id, em)
                            }
                            background: Rectangle {
                                radius: 8
                                color: dEmojiBtn.active
                                    ? Look.tint(Look.accent, 0.22)
                                    : (dEmojiBtn.hovered ? Look.hover : "transparent")
                                border.width: dEmojiBtn.visualFocus ? 2 : (dEmojiBtn.active ? 1 : 0)
                                border.color: dEmojiBtn.visualFocus ? Look.focusRing : Look.accent
                            }
                            contentItem: TaosText {
                                text: dEmojiBtn.modelData.emoji
                                font.pixelSize: 16
                                color: root.reactionColor(dEmojiBtn.modelData.tone)
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                        }
                    }
                }
                Rectangle {
                    anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                    height: 1; color: Look.hairline
                }
            }

            Flickable {
                id: actionScroll
                objectName: "messageActionScroll"
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: deskReactionBar.bottom
                anchors.bottom: parent.bottom
                anchors.margins: 6
                contentWidth: width
                contentHeight: actionCol.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                C.ScrollBar.vertical: C.ScrollBar { policy: C.ScrollBar.AsNeeded }

                Column {
                    id: actionCol
                    width: actionScroll.width
                    spacing: 2

                    Repeater {
                        model: root.actionItems()
                        delegate: C.AbstractButton {
                            id: actBtn
                            objectName: "msgAction_" + modelData.id
                            required property var modelData
                            width: actionCol.width
                            implicitHeight: root.phone ? Math.max(Look.minHit, 48) : 34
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
