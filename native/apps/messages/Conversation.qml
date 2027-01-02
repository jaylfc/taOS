// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The right pane: header, transcript, typing and stall lines, composer.
Item {
    id: root
    required property var engine
    property alias composer: composer
    property alias view: view
    property bool narrow: false
    signal backRequested()
    objectName: "conversation"

    property int newCount: 0
    readonly property bool atBottom: view.originY + view.contentHeight - view.contentY - view.height < 60
    function openSearch() { root.engine.openSearch(); searchBar.focusField() }

    Rectangle { anchors.fill: parent; color: Look.ground }

    // ---- empty: nothing chosen ----------------------------------------------------------------
    MEmpty {
        anchors.centerIn: parent
        width: Math.min(360, parent.width - 32)
        visible: root.engine.selectedId === ""
        glyph: "inbox"
        title: qsTr("Pick a conversation")
        detail: qsTr("Choose a channel or an agent on the left. Control K switches quickly.")
        objectName: "noSelection"
    }

    ColumnLayout {
        anchors.fill: parent
        visible: root.engine.selectedId !== ""
        spacing: 0

        // ---- header ---------------------------------------------------------------------------
        // No fill of its own and no line under it: the header is just its content, with the
        // spacing the design gives it. On a phone every side is 12.
        Item {
            id: header
            Layout.fillWidth: true
            readonly property bool phone: Look.phoneRoom(Window.width)
            readonly property real padTop: phone ? 12 : 24
            readonly property real padRight: phone ? 12 : 28
            readonly property real padLeft: phone ? 12 : 36
            readonly property real padBottom: phone ? 12 : 14
            readonly property bool topicOrGroup: root.engine.selectedType === "topic" || root.engine.selectedType === "group"
            readonly property bool agentDm: !topicOrGroup && root.engine.selectedIsAgent
            implicitHeight: content.implicitHeight + padTop + padBottom
            RowLayout {
                id: content
                anchors.left: parent.left; anchors.right: parent.right
                anchors.top: parent.top; anchors.bottom: parent.bottom
                anchors.leftMargin: header.padLeft; anchors.rightMargin: header.padRight
                anchors.topMargin: header.padTop; anchors.bottomMargin: header.padBottom
                spacing: 10
                RoundButton {
                    id: backBtn
                    objectName: "backBtn"
                    glyph: "chevron-left"
                    accessibleName: qsTr("Back to conversations")
                    visible: root.narrow
                    onClicked: root.backRequested()
                }
                Avatar {
                    id: avatar
                    objectName: "headerAvatar"
                    size: 44
                    filled: true
                    key: header.agentDm && root.engine.selectedAgent !== "" ? root.engine.selectedAgent : root.engine.selectedId
                    glyph: header.topicOrGroup ? "users" : (header.agentDm ? "bot" : "")
                    person: !header.topicOrGroup && !header.agentDm
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    TaosText {
                        id: title
                        Layout.fillWidth: true
                        text: root.engine.selectedName
                        font.pixelSize: Look.title + 2; font.weight: Font.Bold; elide: Text.ElideRight
                        Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
                        objectName: "conversationTitle"
                    }
                    TaosText {
                        id: subtitle
                        objectName: "conversationSubtitle"
                        Layout.fillWidth: true
                        visible: root.engine.selectedSubtitle !== ""
                        text: root.engine.selectedSubtitle
                        font.pixelSize: Look.line; color: Look.textSecondary; elide: Text.ElideRight
                    }
                }
                Chip {
                    visible: !root.engine.live && root.engine.channelsLoaded
                    text: qsTr("paused"); tone: "warning"
                    accessibleName: qsTr("live updates paused")
                    objectName: "pausedChip"
                }
                RoundButton {
                    id: searchChatBtn
                    objectName: "searchChatBtn"
                    glyph: "search"
                    size: root.narrow || header.phone ? Look.minHit : 36
                    accessibleName: qsTr("Search in conversation")
                    visible: root.engine.selectedId !== ""
                    onClicked: {
                        if (root.engine.searchOpen)
                            root.engine.closeSearch()
                        else
                            root.openSearch()
                    }
                }
                RoundButton {
                    id: chatMoreBtn
                    objectName: "chatMoreBtn"
                    glyph: "more"
                    size: root.narrow || header.phone ? Look.minHit : 36
                    accessibleName: qsTr("Conversation options")
                    visible: root.engine.selectedId !== ""
                    onClicked: chatMoreMenu.open()
                }
            }
        }

        SearchBar {
            id: searchBar
            engine: root.engine
            Layout.fillWidth: true
            onClosedByUser: if (!root.narrow) composer.focusInput()
        }

        // ---- transcript -----------------------------------------------------------------------
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: view
                objectName: "transcript"
                anchors.fill: parent
                model: root.engine.messages
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                reuseItems: false
                cacheBuffer: 600
                Accessible.role: Accessible.List
                Accessible.name: qsTr("Messages in %1").arg(root.engine.selectedName)
                C.ScrollBar.vertical: C.ScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined; policy: C.ScrollBar.AsNeeded }
                header: Item {
                    width: view.width; height: root.engine.hasOlder || root.engine.loadingOlder ? 36 : 12
                    TaosText { anchors.centerIn: parent; visible: root.engine.loadingOlder; text: qsTr("Loading earlier messages..."); color: Look.textTertiary; font.pixelSize: Look.small }
                }
                footer: Item { width: view.width; height: 8 }
                delegate: MessageRow {
                    engine: root.engine
                    hiddenForAction: actionSheet.open && actionSheet.phone && actionSheet.messageId === model.msgId
                    highlighted: root.engine.highlightedMessageId === model.msgId
                    onActionsRequested: (m, b, a, lx, ly) => actionSheet.openFor(m, b, a, lx, ly)
                }
                property real heightBefore: 0
                // Where the reader last put the view. Rows that grow as they are laid out
                // move the end away without moving contentY, so it cannot be measured later.
                property bool stick: true
                // Go to the newest after a load? Yes for a fresh history; for a reload
                // applied in place, only if the reader was already there.
                property bool follow: true
                // After going to the end, keep it in view until rows stop settling. The
                // moment counts from the last change, not from the load: on a slow machine
                // building the rows alone can take longer than it. Going to the end also
                // starts it anew, because the view's own reset after a load moves contentY
                // to the start, which ends it just before we go to the end.
                Timer { id: settling; interval: 1500 }
                // Our own scrolling to the end. Row heights are estimates until a row is
                // built, so contentY passes through positions that look like "not at the
                // end" on the way. That is not the reader leaving: it must not clear stick
                // (which ends settling, and then nothing puts the view back).
                property bool toEndRunning: false
                function toEnd() { toEndRunning = true; positionViewAtEnd(); toEndRunning = false; stick = true }
                // decided once the event is over: a jump elsewhere changes these sizes before contentY
                function holdEnd() { if (settling.running) { settling.restart(); Qt.callLater(pin) } }
                function pin() { if (settling.running && stick && !moving) toEnd() }
                onStickChanged: if (!stick) settling.stop()
                Connections {
                    target: root.engine.messages
                    function onModelAboutToBeReset() { view.follow = true }
                    function onAboutToMerge() { view.follow = view.stick }
                }
                onContentHeightChanged: {
                    if (stick && !moving)
                        Qt.callLater(() => { if (view.stick && !view.moving) view.toEnd() })
                    holdEnd()
                }
                onOriginYChanged: holdEnd()
                onHeightChanged: {
                    if (stick) {
                        toEnd()
                        Qt.callLater(toEnd)
                    }
                }
                onMovingChanged: if (moving) settling.stop()
                onContentYChanged: {
                    if (!toEndRunning) stick = originY + contentHeight - contentY - height < 60
                    if (contentY < 40 && !root.engine.loadingOlder && root.engine.hasOlder && moving) { heightBefore = contentHeight; root.engine.loadOlder() }
                }
                onAtYEndChanged: if (atYEnd) root.newCount = 0

                Connections {
                    target: root.engine
                    function onConversationLoaded() {
                        if (!view.follow) return
                        if (root.engine.hasPendingJump || root.engine.highlightedMessageId !== "") return
                        root.newCount = 0
                        view.stick = true
                        settling.restart()
                        snap.restart()
                    }
                    function onMessageAppended(own) {
                        if (own || root.atBottom) snap.restart()
                        else root.newCount += 1
                    }
                    function onOlderLoaded(count) {
                        if (root.engine.hasPendingJump) return
                        Qt.callLater(() => { view.contentY += view.contentHeight - view.heightBefore })
                    }
                    function onJumpRequested(row) {
                        snap.stop()
                        settling.stop()
                        view.stick = false
                        view.follow = false
                        view.positionViewAtIndex(row, ListView.Center)
                        Qt.callLater(() => view.positionViewAtIndex(row, ListView.Center))
                    }
                }
                Timer { id: snap; interval: 30; onTriggered: { view.toEnd(); view.toEnd(); settling.restart() } }
            }

            // loading skeleton
            Column {
                visible: root.engine.messagesLoading && view.count === 0
                objectName: "messagesSkeleton"
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
                spacing: 14
                Repeater {
                    model: 5
                    Row {
                        spacing: 12
                        Rectangle { width: 28; height: 28; radius: 7; color: Look.field }
                        Column {
                            spacing: 6
                            Rectangle { width: 110; height: 10; radius: 4; color: Look.field }
                            Rectangle { width: 120 + (index * 97) % 320; height: 10; radius: 4; color: Look.field }
                        }
                        SequentialAnimation on opacity {
                            running: !Look.reduceMotion && parent.visible; loops: Animation.Infinite
                            NumberAnimation { to: 0.5; duration: 700 }
                            NumberAnimation { to: 1.0; duration: 700 }
                        }
                    }
                }
            }

            MEmpty {
                anchors.centerIn: parent
                width: Math.min(360, parent.width - 32)
                visible: root.engine.messagesError !== ""
                glyph: "alert"; tone: "error"
                title: qsTr("Can't load this conversation")
                detail: root.engine.messagesError
                objectName: "messagesError"
            }
            TaosButton {
                visible: root.engine.messagesError !== ""
                anchors.horizontalCenter: parent.horizontalCenter
                y: parent.height / 2 + 60
                text: qsTr("Try again"); objectName: "messagesRetry"
                onClicked: root.engine.reloadMessages()
            }
            MEmpty {
                anchors.centerIn: parent
                width: Math.min(360, parent.width - 32)
                visible: !root.engine.messagesLoading && root.engine.messagesError === "" && view.count === 0
                glyph: "inbox"
                title: qsTr("No messages yet")
                detail: root.engine.selectedType === "dm" ? qsTr("Say hello to start the conversation.") : qsTr("Be the first to write here.")
                objectName: "noMessages"
            }

            // new messages while reading earlier ones
            C.AbstractButton {
                id: jump
                TouchTarget {}
                visible: !root.atBottom && view.count > 0
                objectName: "jumpToLatest"
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 10 }
                implicitHeight: 28; implicitWidth: jt.implicitWidth + 28
                focusPolicy: Qt.StrongFocus; hoverEnabled: true
                Accessible.role: Accessible.Button
                Accessible.name: root.newCount > 0 ? qsTr("Jump to latest, %1 new messages").arg(root.newCount) : qsTr("Jump to latest")
                onClicked: { view.toEnd(); root.newCount = 0 }
                background: Rectangle { radius: 14; color: Look.raised; border.width: jump.visualFocus ? 2 : 1
                    border.color: jump.visualFocus ? Look.focusRing : Look.hairline }
                contentItem: TaosText { id: jt; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font.weight: Font.Medium; font.pixelSize: Look.small
                    text: root.newCount > 0 ? qsTr("%n new", "", root.newCount) : qsTr("Latest") }
            }
        }

        // ---- typing, stall and send error -----------------------------------------------------
        // A plain Column is the footer: it takes no room when it is empty. Its width comes
        // from the pane, so the column's implicitHeight and the pane cannot feed each other.
        Column {
            id: footerCol
            Layout.fillWidth: true
            // The column starts where the other people's bubbles start (36 + 32 + 10 on a
            // desktop, 12 on a phone) and keeps the pane's right padding.
            Layout.leftMargin: Look.phoneRoom(Window.width) ? 12 : 36 + 32 + 10
            Layout.rightMargin: Look.phoneRoom(Window.width) ? 12 : 36
            Layout.bottomMargin: implicitHeight > 0 ? 6 : 0
            spacing: 2
            property double nowEpochMs: Date.now()
            function formatElapsed(startedMs) {
                const s = Math.max(0, Math.floor((footerCol.nowEpochMs - (startedMs || 0)) / 1000))
                if (s < 60) return s + "s"
                const m = Math.floor(s / 60)
                const r = s % 60
                return m + "m " + (r < 10 ? "0" : "") + r + "s"
            }
            function phasePhrase(phase, detail) {
                const p = (phase || "").toLowerCase()
                if (p === "typing" || (p === "" && (!detail || detail === "")))
                    return qsTr("typing")
                let base = qsTr("thinking")
                if (p === "tool" || p === "tool_call") base = qsTr("using a tool")
                else if (p === "reading") base = qsTr("reading")
                else if (p === "writing") base = qsTr("writing")
                else if (p === "searching") base = qsTr("searching")
                else if (p === "planning") base = qsTr("planning")
                else if (p !== "" && p !== "thinking") base = phase
                return detail && detail !== "" ? (base + " (" + detail + ")") : base
            }
            Timer {
                id: workTimer
                interval: 1000
                repeat: true
                running: root.engine.workingAgents.length > 0
                triggeredOnStart: true
                onTriggered: footerCol.nowEpochMs = Date.now()
            }
            Column {
                id: workRow
                objectName: "workRow"
                visible: root.engine.workingAgents.length > 0
                width: parent.width
                spacing: 2
                Repeater {
                    model: root.engine.workingAgents
                    delegate: RowLayout {
                        required property var modelData
                        width: workRow.width
                        spacing: 8
                        Rectangle {
                            Layout.preferredWidth: 8; Layout.preferredHeight: 8
                            Layout.alignment: Qt.AlignVCenter
                            radius: 4
                            color: Look.accent
                        }
                        TaosText {
                            objectName: "workLine_" + modelData.slug
                            Layout.fillWidth: true
                            text: modelData.name + " is " + footerCol.phasePhrase(modelData.phase, modelData.detail)
                                  + " \u00b7 " + footerCol.formatElapsed(modelData.startedMs)
                            font.pixelSize: Look.line; font.weight: Font.Medium; color: Look.textSecondary
                            wrapMode: Text.Wrap
                            Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
                        }
                    }
                }
            }
            RowLayout {
                id: typingRow
                visible: root.engine.peopleTypingText !== ""
                width: parent.width
                spacing: 8
                Rectangle {
                    id: typingDot
                    Layout.preferredWidth: 8; Layout.preferredHeight: 8
                    Layout.alignment: Qt.AlignVCenter
                    radius: 4
                    color: Look.success
                }
                TaosText {
                    id: typingLine
                    Layout.fillWidth: true
                    text: root.engine.peopleTypingText
                    font.pixelSize: Look.line; font.weight: Font.Medium; color: Look.textSecondary
                    font.italic: false; wrapMode: Text.Wrap
                    objectName: "typingLine"
                    Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
                }
            }
            TaosText {
                visible: root.engine.stallText !== ""
                width: parent.width; text: root.engine.stallText; font.pixelSize: Look.small
                color: root.engine.stalled ? Look.warning : Look.textSecondary; wrapMode: Text.Wrap
                objectName: "stallLine"
                Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
            }
            TaosText {
                visible: root.engine.attachmentNotice !== ""
                width: parent.width; text: root.engine.attachmentNotice; font.pixelSize: Look.small; color: Look.textSecondary; wrapMode: Text.Wrap
                objectName: "attachmentNotice"
                Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
            }
            TaosText {
                visible: root.engine.sendError !== ""
                width: parent.width; text: root.engine.sendError; font.pixelSize: Look.small; color: Look.danger; wrapMode: Text.Wrap
                objectName: "sendError"
                Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text
            }
            TaosText {
                visible: root.engine.messageActionError !== ""
                width: parent.width; text: root.engine.messageActionError; font.pixelSize: Look.small; color: Look.danger; wrapMode: Text.Wrap
                objectName: "messageActionError"
                Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text
            }
        }

        Composer {
            id: composer
            Layout.fillWidth: true
            engine: root.engine
            visible: !root.engine.selectedArchived
        }
        RowLayout {
            objectName: "archivedStrip"
            Layout.fillWidth: true
            Layout.margins: Look.space3
            visible: root.engine.selectedArchived
            spacing: Look.space3
            TaosText {
                Layout.fillWidth: true
                text: qsTr("This chat is in Archived. Restore it to write in it.")
                color: Look.textSecondary; font.pixelSize: Look.small; wrapMode: Text.Wrap
                Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
            }
            TaosButton {
                objectName: "archivedRestore"
                visible: root.engine.isAdmin
                text: qsTr("Restore")
                onClicked: root.engine.restoreChannel(root.engine.selectedId)
            }
        }
    }

    // announce new messages from others to assistive technology
    Item {
        id: live
        property string announcement: ""
        objectName: "liveRegion"
        width: 1; height: 1; opacity: 0
        Accessible.role: Accessible.AlertMessage
        Accessible.name: announcement
        Connections {
            target: root.engine
            function onIncomingMessage(author, text) { live.announcement = author + ": " + text }
        }
    }

    // Message actions overlay (S2): quick reactions + Reply/Copy/Edit/Pin/Unread/Delete
    MessageActionSheet {
        id: actionSheet
        engine: root.engine
        parent: root
        narrow: root.narrow
        onFocusComposerRequested: composer.focusInput()
    }

    // In-app image lightbox (S1)
    Rectangle {
        id: lightbox
        objectName: "imageLightbox"
        anchors.fill: parent
        z: 20
        property string apiUrl: ""
        property string filename: ""
        property string localPath: ""
        visible: apiUrl !== "" || localPath !== ""
        color: Look.tint(Look.ground, 0.92)
        focus: visible

        readonly property string imageSrc: {
            const ver = root.engine.attachmentCacheVersion
            if (ver < 0) return ""
            if (localPath !== "") return "file://" + localPath
            return apiUrl !== "" ? root.engine.attachmentFileUrl(apiUrl) : ""
        }

        function close() {
            apiUrl = ""
            filename = ""
            localPath = ""
        }

        Keys.onEscapePressed: close()

        Connections {
            target: root.engine
            function onLightboxRequested(url, name, local) {
                lightbox.apiUrl = url
                lightbox.filename = name
                lightbox.localPath = local
                lightbox.forceActiveFocus()
            }
        }

        MouseArea {
            anchors.fill: parent
            onClicked: lightbox.close()
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                TaosText {
                    Layout.fillWidth: true
                    text: lightbox.filename
                    color: Look.text
                    font.pixelSize: Look.bodyLarge
                    font.weight: Font.Medium
                    elide: Text.ElideMiddle
                }
                RoundButton {
                    objectName: "lightboxOpenBtn"
                    glyph: "download"
                    accessibleName: qsTr("Open externally")
                    visible: lightbox.apiUrl !== ""
                    onClicked: root.engine.openAttachment(lightbox.apiUrl, lightbox.filename)
                }
                RoundButton {
                    objectName: "closeLightbox"
                    glyph: "x"
                    accessibleName: qsTr("Close image")
                    onClicked: lightbox.close()
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Image {
                    anchors.fill: parent
                    source: lightbox.imageSrc
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                    MouseArea { anchors.fill: parent } // keep clicks on image from dismissing scrim
                }
            }
        }
    }

    // ---- S4: header More menu, Pins sheet, Agent/Channel info sheets -------------------------
    C.Popup {
        id: chatMoreMenu
        objectName: "chatMoreMenu"
        readonly property bool phone: Look.phoneRoom(parent ? parent.width : 0) || Look.isCompact(parent ? parent.width : 0)
        readonly property string level: root.engine.selectedNotificationLevel
        modal: true
        focus: true
        closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
        parent: C.Overlay.overlay
        width: phone ? (parent ? parent.width : 393) : 260
        x: parent ? (phone ? 0 : Math.max(8, parent.width - width - 16)) : 0
        y: parent ? (phone ? parent.height - height : Math.min(parent.height - height - 8, 64)) : 0
        padding: 10
        background: Rectangle {
            radius: Look.radiusCard
            color: Look.ground
            border.width: 1
            border.color: Look.hairline
        }
        C.Overlay.modal: Rectangle { color: Look.scrim; opacity: chatMoreMenu.phone ? 1 : 0.2 }

        contentItem: Column {
            spacing: 2
            TaosText {
                leftPadding: 10; topPadding: 4; bottomPadding: 4
                text: qsTr("Notifications")
                font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textSecondary
            }
            Repeater {
                model: [
                    { id: "all", label: qsTr("All messages"), iconKind: "bell" },
                    { id: "mentions", label: qsTr("Mentions only"), iconKind: "at" },
                    { id: "muted", label: qsTr("Muted"), iconKind: "bell-off" }
                ]
                delegate: C.AbstractButton {
                    id: nOpt
                    required property var modelData
                    objectName: "moreNotif_" + modelData.id
                    width: chatMoreMenu.availableWidth
                    implicitHeight: Math.max(chatMoreMenu.phone ? Look.minHit : 36, nRow.implicitHeight + 12)
                    hoverEnabled: true
                    focusPolicy: Qt.StrongFocus
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: modelData.label
                    Accessible.checked: chatMoreMenu.level === modelData.id
                    onClicked: {
                        root.engine.setNotificationLevel(root.engine.selectedId, modelData.id)
                        chatMoreMenu.close()
                    }
                    background: Rectangle { radius: Look.radiusControl; color: nOpt.hovered ? Look.hover : "transparent" }
                    contentItem: RowLayout {
                        id: nRow
                        anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                        spacing: 10
                        Glyph { visible: nOpt.modelData.iconKind === "bell"; name: "bell"; size: 16; color: Look.textSecondary }
                        Glyph { visible: nOpt.modelData.iconKind === "bell-off"; name: "bell-off"; size: 16; color: Look.textSecondary }
                        MIcon { visible: nOpt.modelData.iconKind === "at"; name: "at"; size: 16; color: Look.textSecondary }
                        TaosText { Layout.fillWidth: true; text: nOpt.modelData.label; font.pixelSize: Look.line }
                        Glyph { name: "check"; size: 16; color: Look.accent; visible: chatMoreMenu.level === nOpt.modelData.id }
                    }
                }
            }
            Rectangle { width: chatMoreMenu.availableWidth; height: 1; color: Look.hairline }
            C.AbstractButton {
                id: pinsOpt
                objectName: "morePins"
                width: chatMoreMenu.availableWidth
                implicitHeight: Math.max(chatMoreMenu.phone ? Look.minHit : 36, pRow.implicitHeight + 12)
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.MenuItem
                Accessible.name: qsTr("Pinned messages")
                onClicked: {
                    chatMoreMenu.close()
                    root.engine.loadChannelPins(root.engine.selectedId)
                    pinsSheet.open()
                }
                background: Rectangle { radius: Look.radiusControl; color: pinsOpt.hovered ? Look.hover : "transparent" }
                contentItem: RowLayout {
                    id: pRow
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                    spacing: 10
                    Glyph { name: "pin"; size: 16; color: Look.textSecondary }
                    TaosText { Layout.fillWidth: true; text: qsTr("Pinned messages"); font.pixelSize: Look.line }
                }
            }
            C.AbstractButton {
                id: infoOpt
                objectName: "moreInfo"
                width: chatMoreMenu.availableWidth
                implicitHeight: Math.max(chatMoreMenu.phone ? Look.minHit : 36, iRow.implicitHeight + 12)
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.MenuItem
                Accessible.name: root.engine.selectedIsAgent ? qsTr("Agent info") : qsTr("Channel info")
                onClicked: {
                    chatMoreMenu.close()
                    if (root.engine.selectedIsAgent)
                        agentInfoSheet.show(root.engine.selectedAgent)
                    else
                        channelInfoSheet.open()
                }
                background: Rectangle { radius: Look.radiusControl; color: infoOpt.hovered ? Look.hover : "transparent" }
                contentItem: RowLayout {
                    id: iRow
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                    spacing: 10
                    Glyph { name: "info"; size: 16; color: Look.textSecondary }
                    TaosText {
                        Layout.fillWidth: true
                        text: root.engine.selectedIsAgent ? qsTr("Agent info") : qsTr("Channel info")
                        font.pixelSize: Look.line
                    }
                }
            }
        }
    }

    PinsSheet {
        id: pinsSheet
        engine: root.engine
        onJumpRequested: (messageId) => root.engine.jumpToMessage(messageId)
    }

    AgentInfoSheet {
        id: agentInfoSheet
        engine: root.engine
    }

    C.Popup {
        id: channelInfoSheet
        objectName: "channelInfoSheet"
        modal: true
        focus: true
        closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
        parent: C.Overlay.overlay
        width: Math.min(360, (parent ? parent.width : 400) - 32)
        x: parent ? Math.round((parent.width - width) / 2) : 0
        y: parent ? Math.round((parent.height - height) / 2) : 0
        padding: 18
        background: Rectangle {
            radius: Look.radiusCard
            color: Look.ground
            border.width: 1
            border.color: Look.hairline
        }
        C.Overlay.modal: Rectangle { color: Look.scrim }
        contentItem: ColumnLayout {
            spacing: 8
            TaosText {
                Layout.fillWidth: true
                text: root.engine.selectedName
                font.pixelSize: Look.title; font.weight: Font.Bold
                elide: Text.ElideRight
            }
            TaosText {
                Layout.fillWidth: true
                visible: root.engine.selectedTopic !== ""
                text: root.engine.selectedTopic
                font.pixelSize: Look.line; color: Look.textSecondary; wrapMode: Text.Wrap
            }
            TaosText {
                Layout.fillWidth: true
                text: qsTr("Members: %1").arg(root.engine.selectedMembers.length)
                font.pixelSize: Look.line; color: Look.textSecondary
            }
            TaosText {
                objectName: "channelInfoNotif"
                Layout.fillWidth: true
                readonly property string lvl: root.engine.selectedNotificationLevel
                readonly property string lvlLabel: lvl === "muted" ? qsTr("Muted") : (lvl === "mentions" ? qsTr("Mentions only") : qsTr("All messages"))
                text: qsTr("Notifications: %1").arg(lvlLabel)
                font.pixelSize: Look.line; color: Look.textSecondary
            }
        }
    }
}
