// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One message in the transcript: bubbles, run grouping, avatar, metadata.
Item {
    id: root
    required property var model
    required property var engine
    required property int index
    property bool hiddenForAction: false
    property bool highlighted: false
    signal actionsRequested(var msgModel, var bubbleItem, var anchorItem, real localX, real localY)
    width: ListView.view ? ListView.view.width : 600
    implicitHeight: col.implicitHeight
    height: implicitHeight
    objectName: "messageRow"

    readonly property bool own: model.own
    readonly property bool deleted: model.deleted
    readonly property bool failed: model.state === "failed"
    readonly property bool sending: model.state === "sending"
    readonly property bool collapsedLong: model.isLong && !model.expanded
    readonly property bool phone: Look.phoneRoom(Window.width)
    readonly property real edge: phone ? 12 : 36
    readonly property real bubbleMax: phone ? 290 : 560
    readonly property real avail: Math.max(44, root.width - edge * 2 - (!own && !phone ? 42 : 0))
    readonly property real textLimit: Math.max(40, Math.min(bubbleMax, avail) - 30)
    readonly property bool showAvatar: !own && !phone && model.groupEnd && !deleted
    readonly property bool showMetaOther: !own && model.groupStart && !deleted
    readonly property bool showMetaOwn: own && model.groupStart && !deleted
    readonly property bool showWorking: !deleted && (model.state === "streaming" || model.state === "pending") && model.parts.length === 0
    readonly property bool showBubble: !deleted && (model.parts.length > 0 || model.isLong || model.content !== "")
    readonly property var listView: ListView.view
    readonly property real viewTop: listView ? listView.contentY : -1e9
    readonly property real viewBottom: listView ? listView.contentY + listView.height : 1e9

    HoverHandler { id: hover }

    Accessible.role: Accessible.ListItem
    Accessible.name: model.authorName
        + (model.authorType === "agent" ? qsTr(", agent") : "")
        + ", " + model.fullTime + ". "
        + (deleted ? qsTr("Message deleted") : summary)
        + (failed ? qsTr(". Not sent") : sending ? qsTr(". Sending") : "")

    readonly property string summary: {
        let t = model.content
        return t.length > 400 ? t.substring(0, 400) + "..." : t
    }

    // "Message deleted", in the same face as the line in the bubble.
    TaosText {
        id: deletedMeasure
        visible: false
        text: qsTr("Message deleted")
        font.italic: true
        font.pixelSize: Look.bodyLarge
        wrapMode: Text.NoWrap
    }
    // The bubble is as wide as what is shown, plus the padding, and never under 44.
    // Until that measure exists, use the full limit: a row born narrow (the old 60)
    // is very tall, then short, and the list lays itself out without end.
    readonly property real bubbleWidth: {
        const known = root.deleted ? deletedMeasure.implicitWidth : parts.naturalWidth
        const inner = known > 0 ? Math.min(root.textLimit, known) : root.textLimit
        return Math.max(44, inner + 30)
    }

    Column {
        id: col
        width: parent.width
        spacing: 0

        // day separator: plain centred text, no lines/frame
        Item {
            visible: model.dayLabel !== ""
            width: parent.width; height: visible ? 34 : 0
            TaosText {
                anchors.centerIn: parent
                text: model.dayLabel
                font.pixelSize: Look.small
                font.weight: Font.DemiBold
                color: Look.textTertiary
                Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
            }
        }
        // first unread line stays as before
        Item {
            visible: model.newDivider
            width: parent.width; height: visible ? 22 : 0
            objectName: "newDivider"
            Rectangle { anchors.verticalCenter: parent.verticalCenter; x: 16; width: parent.width - 32; height: 1; color: Look.text; opacity: 0.35 }
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter; anchors.right: parent.right; anchors.rightMargin: 16
                width: nt.implicitWidth + 12; height: 16; radius: 8; color: Look.text
                TaosText { id: nt; anchors.centerIn: parent; text: qsTr("New"); font.pixelSize: Look.caption
                           font.weight: Font.DemiBold; color: Look.ground
                           Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: qsTr("New messages from here") }
            }
        }

        Item {
            id: rowContainer
            width: parent.width
            height: Math.max(root.phone ? Look.minHit : 0, rowBody.implicitHeight + (model.groupStart ? 14 : 4))

            // Phone long-press (Option A): full row height (>= Look.minHit) over the bubble column
            // opens the quick-reactions + actions overlay while keeping empty middle space free.
            // Desktop right-click opens the same overlay.
            Item {
                id: bubblePressArea
                objectName: "bubblePressArea"
                x: rowBody.x + bubble.x
                y: 0
                width: bubble.width
                height: parent.height
                TapHandler {
                    enabled: root.phone && !root.deleted && !root.model.isLocal
                    acceptedDevices: PointerDevice.TouchScreen
                    longPressThreshold: 0.5
                    onLongPressed: root.actionsRequested(root.model, bubble, bubble, 0, 0)
                }
                TapHandler {
                    enabled: !root.phone && !root.deleted && !root.model.isLocal
                    acceptedButtons: Qt.RightButton
                    onTapped: (ev) => root.actionsRequested(root.model, bubble, bubblePressArea, ev.position.x, ev.position.y)
                }
            }

            // Avatar for last message of an other's run (desktop only), foot level with bubble foot.
            // Loaded only when shown, and hidden when scrolled past the viewport edge so Shape
            // glyphs never paint over the header or composer on the software renderer.
            Loader {
                id: avatarLoader
                active: root.showAvatar
                readonly property real contentTop: root.y + rowContainer.y + y
                visible: root.showAvatar && (!root.listView || (contentTop >= root.viewTop && contentTop + 32 <= root.viewBottom))
                x: root.edge
                y: rowBody.y + bubble.y + bubble.height - 32
                sourceComponent: Avatar {
                    size: 32
                    filled: true
                    key: root.model.authorId
                    glyph: root.model.authorType === "agent" ? "bot" : ""
                    person: root.model.authorType !== "agent"
                    name: root.model.authorName
                }
            }

            Column {
                id: rowBody
                y: model.groupStart ? 14 : 4
                x: root.own ? root.edge : (root.phone ? root.edge : root.edge + 42)
                width: root.avail
                spacing: 4

                // Run header
                Item {
                    visible: root.showMetaOther
                    width: parent.width
                    height: visible ? metaOther.implicitHeight : 0
                    Row {
                        id: metaOther
                        x: 15
                        spacing: 8
                        TaosText {
                            text: root.model.authorName
                            font.pixelSize: Look.small
                            font.weight: Font.DemiBold
                            color: Look.textSecondary
                        }
                        TaosText {
                            text: root.model.timeText
                            font.pixelSize: Look.small
                            color: Look.textTertiary
                            font.features: { "tnum": 1 }
                            Accessible.ignored: true
                        }
                        TaosText { visible: root.model.edited; text: qsTr("(edited)"); font.pixelSize: Look.small; color: Look.textTertiary }
                    }
                }
                Item {
                    visible: root.showMetaOwn
                    width: parent.width
                    height: visible ? metaOwn.implicitHeight : 0
                    Row {
                        id: metaOwn
                        anchors.right: parent.right
                        anchors.rightMargin: 15
                        spacing: 8
                        TaosText {
                            text: root.model.timeText
                            font.pixelSize: Look.small
                            color: Look.textTertiary
                            font.features: { "tnum": 1 }
                            Accessible.ignored: true
                        }
                        TaosText { visible: root.model.edited; text: qsTr("(edited)"); font.pixelSize: Look.small; color: Look.textTertiary }
                    }
                }

                // Bubble
                Rectangle {
                    id: bubble
                    objectName: "bubble"
                    visible: root.showBubble || root.deleted
                    opacity: root.hiddenForAction ? 0 : 1
                    x: root.own ? parent.width - width : 0
                    width: root.bubbleWidth
                    radius: 20
                    color: root.deleted ? "transparent" : (root.own ? Look.accent : Look.card)
                    border.width: root.highlighted ? 2 : (root.deleted ? 1 : 0)
                    border.color: root.highlighted ? (root.own ? Look.text : Look.accent) : Look.hairline
                    implicitHeight: bubbleContent.implicitHeight + 20
                    height: implicitHeight

                    Column {
                        id: bubbleContent
                        x: 15
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 30
                        spacing: 0

                        TaosText {
                            visible: root.deleted
                            width: parent.width
                            text: qsTr("Message deleted")
                            font.italic: true
                            color: Look.textTertiary
                            font.pixelSize: Look.bodyLarge
                        }

                        // Subtle reply quote when replying to an earlier message
                        Rectangle {
                            id: replyQuote
                            objectName: "replyQuote"
                            visible: !root.deleted && root.model.replyPreview !== ""
                            width: parent.width
                            implicitHeight: visible ? replyQuoteCol.implicitHeight + 10 : 0
                            height: implicitHeight
                            radius: 8
                            color: root.own ? Look.tint(Look.accentText, 0.14) : Look.hover
                            Column {
                                id: replyQuoteCol
                                anchors.left: parent.left; anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.leftMargin: 10; anchors.rightMargin: 8
                                spacing: 1
                                TaosText {
                                    width: parent.width
                                    text: root.model.replyAuthor
                                    font.pixelSize: Look.caption
                                    font.weight: Font.DemiBold
                                    color: root.own ? Look.accentText : Look.textSecondary
                                    elide: Text.ElideRight
                                }
                                TaosText {
                                    width: parent.width
                                    text: root.model.replyPreview
                                    font.pixelSize: Look.small
                                    color: root.own ? Look.tint(Look.accentText, 0.85) : Look.textTertiary
                                    elide: Text.ElideRight
                                }
                            }
                        }

                        Item {
                            id: bodyClip
                            visible: !root.deleted && root.showBubble
                            width: parent.width
                            implicitHeight: root.collapsedLong ? Math.min(parts.implicitHeight, 340) : parts.implicitHeight
                            height: implicitHeight
                            clip: root.collapsedLong

                            MessageParts {
                                id: parts
                                width: parent.width
                                limit: root.textLimit
                                parts: root.model.parts
                                engine: root.engine
                                hovered: hover.hovered
                                onAccent: root.own
                                ink: root.own ? Look.accentText : Look.text
                                muteInk: root.own ? Look.tint(Look.accentText, 0.75) : Look.textSecondary
                                readonly property real partsOriginY: root.y + rowContainer.y + rowBody.y + bubble.y + bubbleContent.y + bodyClip.y
                                clipTop: root.listView ? root.viewTop - partsOriginY : -1e9
                                clipBottom: root.listView ? root.viewBottom - partsOriginY : 1e9
                            }
                            Rectangle {
                                visible: root.collapsedLong
                                anchors.bottom: parent.bottom; width: parent.width; height: 28
                                gradient: Gradient {
                                    GradientStop { position: 0; color: "transparent" }
                                    GradientStop { position: 1; color: root.own ? Look.accent : Look.card }
                                }
                            }
                        }
                    }
                }

                // Edited marker for later messages of a run (under bubble).
                TaosText {
                    visible: !root.model.groupStart && root.model.edited && !root.deleted
                    x: root.own ? parent.width - implicitWidth - 15 : 15
                    text: qsTr("(edited)")
                    font.pixelSize: Look.small
                    color: Look.textTertiary
                }

                // Status / actions under bubble, on its side (grows left for own messages, never leaves the pane).
                // Tight to its own bubble (4 px via rowBody.spacing), with extra space below so it
                // clearly belongs to this message rather than the next one (>= 12 px).
                Column {
                    id: statusBlock
                    objectName: "statusBlock"
                    width: parent.width
                    spacing: 4
                    bottomPadding: 10
                    visible: !root.deleted && (root.model.isLong || root.showWorking
                             || root.model.state === "streaming" || root.model.state === "error"
                             || root.model.reactionsText !== "" || root.model.replyCount > 0
                             || root.model.pinned || root.sending || root.failed
                             || (root.own && root.model.isLatestOwn && root.model.receipt !== ""))
                    // show more
                    C.AbstractButton {
                        id: moreBtn
                        x: root.own ? parent.width - width : 0
                        topInset: Look.phoneRoom(Window.width) ? (Look.minHit - 22) / 2 : 0
                        bottomInset: topInset
                        visible: root.model.isLong && !root.deleted
                        objectName: "showMore"
                        implicitHeight: 22 + 2 * topInset; implicitWidth: moreText.implicitWidth + 12
                        focusPolicy: Qt.StrongFocus; hoverEnabled: true
                        Accessible.role: Accessible.Button
                        Accessible.name: root.model.expanded ? qsTr("Show less") : qsTr("Show more")
                        onClicked: root.engine.messages.toggleExpanded(root.model.msgId)
                        background: Rectangle { radius: 5; color: moreBtn.hovered ? Look.hover : "transparent"
                            border.width: moreBtn.visualFocus ? 2 : 0; border.color: Look.focusRing }
                        contentItem: TaosText { id: moreText; verticalAlignment: moreBtn.topInset > 0 ? Text.AlignVCenter : Text.AlignTop
                            text: root.model.expanded ? qsTr("Show less") : qsTr("Show more")
                            font.pixelSize: Look.small; font.weight: Font.Medium; color: Look.textSecondary }
                    }
                    TaosText {
                        id: workingLine
                        visible: root.showWorking
                        width: parent.width
                        wrapMode: Text.Wrap
                        horizontalAlignment: root.own ? Text.AlignRight : Text.AlignLeft
                        text: qsTr("Working...")
                        color: Look.textTertiary; font.pixelSize: Look.small
                        Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
                    }
                    TaosText {
                        id: typingLine
                        visible: !root.deleted && !root.showWorking && root.model.state === "streaming"
                        width: parent.width
                        wrapMode: Text.Wrap
                        horizontalAlignment: root.own ? Text.AlignRight : Text.AlignLeft
                        text: qsTr("Typing...")
                        color: Look.textTertiary; font.pixelSize: Look.small
                        Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
                    }
                    TaosText {
                        id: errorLine
                        visible: !root.deleted && root.model.state === "error"
                        width: parent.width
                        wrapMode: Text.Wrap
                        horizontalAlignment: root.own ? Text.AlignRight : Text.AlignLeft
                        text: qsTr("The reply stopped with an error."); color: Look.danger; font.pixelSize: Look.small
                        Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
                    }
                    Row {
                        id: receiptRow
                        objectName: "receiptIndicator"
                        readonly property string rState: root.model.receipt || ""
                        readonly property string rAt: root.model.receiptAt || ""
                        readonly property string label: {
                            const base = rState === "seen" ? qsTr("Seen") : (rState === "delivered" ? qsTr("Delivered") : qsTr("Sent"))
                            return (rState !== "sent" && rAt !== "") ? (base + " \u00b7 " + rAt) : base
                        }
                        visible: root.own && root.model.isLatestOwn && !root.deleted && !root.sending && !root.failed && rState !== ""
                        x: parent.width - implicitWidth
                        spacing: 4
                        Accessible.ignored: false
                        Accessible.role: Accessible.StaticText
                        Accessible.name: label
                        Glyph {
                            name: receiptRow.rState === "sent" ? "check" : "checks"
                            size: 13
                            color: receiptRow.rState === "seen" ? Look.accent : Look.textTertiary
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        TaosText {
                            text: receiptRow.label
                            font.pixelSize: Look.small
                            color: receiptRow.rState === "seen" ? Look.accent : Look.textTertiary
                        }
                    }
                    Row {
                        id: pinnedBadge
                        objectName: "pinnedBadge"
                        readonly property real pinTop: root.y + rowContainer.y + rowBody.y + statusBlock.y + y
                        visible: root.model.pinned && !root.deleted
                        opacity: (!root.listView || (pinTop >= root.viewTop && pinTop + implicitHeight <= root.viewBottom)) ? 1 : 0
                        x: root.own ? parent.width - implicitWidth : 0
                        spacing: 4
                        MIcon { name: "pin"; size: 12; color: Look.textTertiary; anchors.verticalCenter: parent.verticalCenter }
                        TaosText {
                            text: qsTr("Pinned")
                            font.pixelSize: Look.small
                            color: Look.textTertiary
                            Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
                        }
                    }
                    Flow {
                        id: reactionsFlow
                        objectName: "reactionsFlow"
                        visible: root.model.reactions.length > 0 && !root.deleted
                        width: parent.width
                        layoutDirection: root.own ? Qt.RightToLeft : Qt.LeftToRight
                        spacing: 6
                        Repeater {
                            model: root.model.reactions
                            delegate: C.AbstractButton {
                                id: reactPill
                                objectName: "reactionPill"
                                required property var modelData
                                readonly property bool active: modelData.reacted
                                topInset: root.phone ? Math.max(0, (Look.minHit - 26) / 2) : 0
                                bottomInset: topInset
                                implicitWidth: Math.max(root.phone ? Look.minHit : 36, pillText.implicitWidth + 16)
                                implicitHeight: 26 + 2 * topInset
                                hoverEnabled: true
                                focusPolicy: Qt.StrongFocus
                                Accessible.role: Accessible.Button
                                Accessible.name: qsTr("%1 %2").arg(modelData.emoji).arg(modelData.count)
                                onClicked: root.engine.toggleReaction(root.model.msgId, modelData.emoji)
                                background: Rectangle {
                                    radius: 13
                                    color: reactPill.active
                                        ? Look.tint(Look.accent, 0.2)
                                        : (reactPill.hovered ? Look.hover : Look.card)
                                    border.width: reactPill.visualFocus ? 2 : 1
                                    border.color: reactPill.visualFocus ? Look.focusRing : (reactPill.active ? Look.accent : Look.hairline)
                                }
                                contentItem: TaosText {
                                    id: pillText
                                    text: reactPill.modelData.emoji + " " + reactPill.modelData.count
                                    font.pixelSize: Look.small
                                    color: reactPill.active ? Look.accent : Look.textSecondary
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                            }
                        }
                    }
                    TaosText {
                        id: repliesLine
                        visible: root.model.replyCount > 0
                        width: parent.width
                        wrapMode: Text.Wrap
                        horizontalAlignment: root.own ? Text.AlignRight : Text.AlignLeft
                        text: qsTr("%n replies", "", root.model.replyCount); font.pixelSize: Look.small; color: Look.textSecondary
                    }
                    RowLayout {
                        id: sendState
                        visible: root.sending || root.failed
                        width: parent.width
                        spacing: 8
                        TaosText {
                            objectName: "sendErrorText"
                            Layout.fillWidth: true
                            horizontalAlignment: root.own ? Text.AlignRight : Text.AlignLeft
                            wrapMode: Text.Wrap
                            text: root.sending ? qsTr("Sending...") : qsTr("Not sent. %1").arg(root.model.errorText)
                            color: root.failed ? Look.danger : Look.textTertiary; font.pixelSize: Look.small
                            Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
                        }
                        TaosButton { visible: root.failed; text: qsTr("Retry"); objectName: "retrySend"
                                     onClicked: root.engine.retry(root.model.msgId) }
                        TaosButton { visible: root.failed; text: qsTr("Discard"); objectName: "discardSend"
                                     onClicked: root.engine.discard(root.model.msgId) }
                    }
                }
            }

            // Hover action bar beside the bubble (outside, on the free side), desktop only.
            Row {
                id: hoverBar
                objectName: "messageHoverBar"
                readonly property real contentTop: root.y + rowContainer.y + y
                readonly property bool barActive: hover.hovered || reactBtn.activeFocus || replyBtn.activeFocus || copyBtn.activeFocus || moreActionBtn.activeFocus
                visible: !root.phone && !root.deleted && !root.sending && !root.model.isLocal && root.showBubble
                         && (!root.listView || (contentTop >= root.viewTop && contentTop + height <= root.viewBottom))
                opacity: barActive ? 1 : 0
                spacing: 2
                x: root.own ? Math.max(4, rowBody.x + bubble.x - width - 6) : Math.min(parent.width - width - 4, rowBody.x + bubble.x + bubble.width + 6)
                y: rowBody.y + bubble.y + 4

                C.AbstractButton {
                    id: reactBtn
                    objectName: "reactMessage"
                    width: 24; height: 24
                    focusPolicy: Qt.StrongFocus; hoverEnabled: true
                    Accessible.role: Accessible.Button; Accessible.name: qsTr("Add reaction")
                    onClicked: root.actionsRequested(root.model, bubble, reactBtn, reactBtn.width / 2, reactBtn.height)
                    background: Rectangle { radius: 5; color: reactBtn.hovered ? Look.raised : "transparent"
                        border.width: reactBtn.visualFocus ? 2 : 0; border.color: Look.focusRing }
                    contentItem: MIcon { anchors.centerIn: parent; name: "smile"; size: 14; color: Look.textSecondary }
                }
                C.AbstractButton {
                    id: replyBtn
                    objectName: "replyMessage"
                    width: 24; height: 24
                    focusPolicy: Qt.StrongFocus; hoverEnabled: true
                    Accessible.role: Accessible.Button; Accessible.name: qsTr("Reply to message")
                    onClicked: root.engine.startReply(root.model.msgId)
                    background: Rectangle { radius: 5; color: replyBtn.hovered ? Look.raised : "transparent"
                        border.width: replyBtn.visualFocus ? 2 : 0; border.color: Look.focusRing }
                    contentItem: MIcon { anchors.centerIn: parent; name: "reply"; size: 14; color: Look.textSecondary }
                }
                C.AbstractButton {
                    id: copyBtn
                    objectName: "copyMessage"
                    width: 24; height: 24
                    focusPolicy: Qt.StrongFocus; hoverEnabled: true
                    Accessible.role: Accessible.Button; Accessible.name: qsTr("Copy message text")
                    onClicked: root.engine.copyText(root.model.content)
                    background: Rectangle { radius: 5; color: copyBtn.hovered ? Look.raised : "transparent"
                        border.width: copyBtn.visualFocus ? 2 : 0; border.color: Look.focusRing }
                    contentItem: MIcon { anchors.centerIn: parent; name: "copy"; size: 14; color: Look.textSecondary }
                }
                C.AbstractButton {
                    id: moreActionBtn
                    objectName: "moreMessageActions"
                    width: 24; height: 24
                    focusPolicy: Qt.StrongFocus; hoverEnabled: true
                    Accessible.role: Accessible.Button; Accessible.name: qsTr("More message actions")
                    onClicked: root.actionsRequested(root.model, bubble, moreActionBtn, moreActionBtn.width / 2, moreActionBtn.height)
                    background: Rectangle { radius: 5; color: moreActionBtn.hovered ? Look.raised : "transparent"
                        border.width: moreActionBtn.visualFocus ? 2 : 0; border.color: Look.focusRing }
                    contentItem: MIcon { anchors.centerIn: parent; name: "more"; size: 14; color: Look.textSecondary }
                }
            }
        }
    }
}
