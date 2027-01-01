// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Dialogs as D
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The composer: multi-line, Enter sends, Shift+Enter inserts a newline, @mention
// autocomplete over the channel's members.
Item {
    id: root
    required property var engine
    property alias text: area.text
    property alias area: area
    property alias sendButton: sendBtn
    readonly property bool narrow: Look.phoneRoom(Window.width)
    // The column is the whole composer (optional pending attachments strip + input row)
    // plus the room below the row (24 desktop, 12 on a phone).
    implicitHeight: composerCol.implicitHeight + (narrow ? 12 : 24)
    objectName: "composer"

    property var candidates: []
    property int candidateIndex: 0

    function focusInput() { area.forceActiveFocus() }
    function focusOnOpen() {
        if (!narrow)
            area.forceActiveFocus()
    }
    function loadDraft() { area.text = engine.draft(engine.selectedId) }
    function updateMentions() {
        candidates = engine.mentionCandidates(area.text, area.cursorPosition)
        if (candidateIndex >= candidates.length) candidateIndex = 0
    }
    function accept(slug) {
        const cur = area.cursorPosition
        const t = engine.insertMention(area.text, cur, slug)
        const at = engine.mentionAtIndex(area.text, cur)
        area.text = t
        area.cursorPosition = at + slug.length + 2
        candidates = []
    }
    function submit() {
        if (root.engine.editingId !== "") {
            if (area.text.trim() === "") return
            engine.submitEdit(area.text)
            candidates = []
            return
        }
        if (root.engine.uploading || root.engine.hasFailedAttachments) return
        if (area.text.trim() === "" && !root.engine.hasReadyAttachments) return
        engine.send(area.text)
        area.text = ""
        candidates = []
    }

    D.FileDialog {
        id: filePicker
        title: qsTr("Attach files")
        fileMode: D.FileDialog.OpenFiles
        onAccepted: root.engine.attachFiles(selectedFiles)
    }

    DropArea {
        anchors.fill: parent
        enabled: root.engine.selectedId !== ""
        onDropped: (drop) => {
            if (drop.hasUrls)
                root.engine.attachFiles(drop.urls)
        }
    }

    Connections {
        target: root.engine
        function onSelectedChanged() { root.loadDraft(); root.focusOnOpen() }
        function onEditingChanged() {
            if (root.engine.editingId !== "") {
                area.text = root.engine.editingOriginal
                area.cursorPosition = area.text.length
                root.focusInput()
            } else {
                root.loadDraft()
            }
        }
        function onReplyChanged() {
            if (root.engine.replyToId !== "")
                root.focusInput()
        }
    }

    // mention popup, above the field
    Rectangle {
        id: pop
        objectName: "mentionPopup"
        visible: root.candidates.length > 0
        x: composerCol.x + box.x
        width: Math.min(260, box.width)
        // a phone gives each suggestion a full target
        readonly property int rowHeight: Look.phoneRoom(Window.width) ? Look.minHit : 28
        height: pl.count * rowHeight + 8
        y: composerCol.y + row.y - height - 2
        radius: Look.radiusCard
        color: Look.raised; border.width: 1; border.color: Look.hairline
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Mention suggestions")
        ListView {
            id: pl
            anchors.fill: parent; anchors.margins: 4
            model: root.candidates
            interactive: false
            delegate: Rectangle {
                required property string modelData
                required property int index
                width: pl.width; height: pop.rowHeight; radius: 5
                color: index === root.candidateIndex ? Look.selection : "transparent"
                Accessible.role: Accessible.ListItem
                Accessible.name: "@" + modelData
                Accessible.selected: index === root.candidateIndex
                TaosText { anchors.verticalCenter: parent.verticalCenter; x: 8; text: "@" + modelData }
                MouseArea { anchors.fill: parent; onClicked: root.accept(modelData) }
            }
        }
    }

    // The height of exactly six lines, measured with the field's own font so the box stops
    // at six lines and scrolls inside from there. Hidden, so it takes no room.
    Text {
        id: measure
        visible: false
        width: 100000
        font.family: area.font.family
        font.pixelSize: area.font.pixelSize
        font.weight: area.font.weight
        text: "x\nx\nx\nx\nx\nx"
        wrapMode: Text.NoWrap
    }

    Column {
        id: composerCol
        x: root.narrow ? 12 : 36
        y: 0
        width: parent.width - (root.narrow ? 24 : 72)
        spacing: 8

        Rectangle {
            id: modeBanner
            objectName: "composerModeBanner"
            readonly property bool isEditing: root.engine.editingId !== ""
            readonly property bool isReplying: !isEditing && root.engine.replyToId !== ""
            visible: isEditing || isReplying
            width: parent.width
            height: visible ? (root.narrow ? Math.max(Look.minHit, bannerRow.implicitHeight + 10) : Math.max(36, bannerRow.implicitHeight + 10)) : 0
            radius: 12
            color: Look.card
            border.width: 1
            border.color: Look.hairline

            RowLayout {
                id: bannerRow
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 6
                spacing: 8
                MIcon {
                    name: modeBanner.isEditing ? "edit" : "reply"
                    size: 14
                    color: Look.accent
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    TaosText {
                        Layout.fillWidth: true
                        text: modeBanner.isEditing
                            ? qsTr("Editing message")
                            : qsTr("Replying to %1").arg(root.engine.replyToAuthor)
                        font.pixelSize: Look.caption
                        font.weight: Font.DemiBold
                        color: Look.accent
                        elide: Text.ElideRight
                    }
                    TaosText {
                        Layout.fillWidth: true
                        visible: !modeBanner.isEditing && root.engine.replyToPreview !== ""
                        text: root.engine.replyToPreview
                        font.pixelSize: Look.small
                        color: Look.textSecondary
                        elide: Text.ElideRight
                    }
                }
                C.AbstractButton {
                    id: cancelModeBtn
                    objectName: "cancelComposerMode"
                    implicitWidth: root.narrow ? Look.minHit : 28
                    implicitHeight: root.narrow ? Look.minHit : 28
                    hoverEnabled: true
                    focusPolicy: Qt.StrongFocus
                    Accessible.role: Accessible.Button
                    Accessible.name: modeBanner.isEditing ? qsTr("Cancel edit") : qsTr("Cancel reply")
                    onClicked: {
                        if (modeBanner.isEditing) root.engine.cancelEdit()
                        else root.engine.cancelReply()
                    }
                    background: Rectangle {
                        radius: height / 2
                        color: cancelModeBtn.hovered ? Look.hover : "transparent"
                        border.width: cancelModeBtn.visualFocus ? 2 : 0
                        border.color: Look.focusRing
                    }
                    contentItem: MIcon { anchors.centerIn: parent; name: "x"; size: 14; color: Look.textSecondary }
                }
            }
        }

        Flickable {
            id: pendingStrip
            objectName: "pendingAttachments"
            visible: root.engine.pendingAttachments.length > 0
            width: parent.width
            height: visible ? (root.narrow ? Look.minHit + 8 : 46) : 0
            contentWidth: pendingRow.implicitWidth
            contentHeight: height
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            flickableDirection: Flickable.HorizontalFlick

            Row {
                id: pendingRow
                spacing: 8
                Repeater {
                    model: root.engine.pendingAttachments
                    delegate: Rectangle {
                        id: chip
                        objectName: "pendingAttachmentChip"
                        required property var modelData
                        required property int index
                        height: root.narrow ? Look.minHit + 4 : 40
                        width: chipRow.implicitWidth + 16
                        radius: 12
                        color: Look.card
                        border.width: 1
                        border.color: modelData.error !== "" ? Look.danger : Look.hairline

                        Row {
                            id: chipRow
                            anchors.centerIn: parent
                            spacing: 6
                            Item {
                                width: 24; height: 24
                                anchors.verticalCenter: parent.verticalCenter
                                Rectangle {
                                    anchors.fill: parent
                                    radius: 6
                                    clip: true
                                    color: Look.field
                                    Image {
                                        anchors.fill: parent
                                        visible: chip.modelData.isImage === true && chip.modelData.localPath !== ""
                                        source: visible ? ("file://" + chip.modelData.localPath) : ""
                                        fillMode: Image.PreserveAspectCrop
                                        asynchronous: true
                                    }
                                    Glyph {
                                        anchors.centerIn: parent
                                        visible: !(chip.modelData.isImage === true && chip.modelData.localPath !== "")
                                        name: "file"
                                        size: 14
                                        color: Look.textSecondary
                                    }
                                }
                            }
                            TaosText {
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.min(implicitWidth, 140)
                                elide: Text.ElideMiddle
                                text: chip.modelData.uploading ? qsTr("Uploading %1...").arg(chip.modelData.filename) : chip.modelData.filename
                                font.pixelSize: Look.small
                                color: chip.modelData.error !== "" ? Look.danger : Look.text
                            }
                            C.AbstractButton {
                                id: retryChipBtn
                                objectName: "retryAttachment"
                                visible: chip.modelData.error !== ""
                                anchors.verticalCenter: parent.verticalCenter
                                implicitWidth: Math.max(root.narrow ? Look.minHit : 0, retryLbl.implicitWidth + 12)
                                width: implicitWidth
                                height: root.narrow ? Look.minHit : 24
                                focusPolicy: Qt.StrongFocus
                                hoverEnabled: true
                                Accessible.role: Accessible.Button
                                Accessible.name: qsTr("Try again %1").arg(chip.modelData.filename)
                                onClicked: root.engine.retryPendingAttachment(chip.index)
                                background: Rectangle {
                                    radius: 6
                                    color: retryChipBtn.hovered ? Look.hover : "transparent"
                                    border.width: retryChipBtn.visualFocus ? 2 : 0
                                    border.color: Look.focusRing
                                }
                                contentItem: TaosText {
                                    id: retryLbl
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                    text: qsTr("Try again")
                                    font.pixelSize: Look.caption
                                    font.weight: Font.Medium
                                    color: Look.accent
                                }
                            }
                            C.AbstractButton {
                                id: rmBtn
                                objectName: "removeAttachment"
                                anchors.verticalCenter: parent.verticalCenter
                                width: root.narrow ? Look.minHit : 24
                                height: root.narrow ? Look.minHit : 24
                                focusPolicy: Qt.StrongFocus
                                hoverEnabled: true
                                Accessible.role: Accessible.Button
                                Accessible.name: qsTr("Remove %1").arg(chip.modelData.filename)
                                onClicked: root.engine.removePendingAttachment(chip.index)
                                background: Rectangle {
                                    radius: 12
                                    color: rmBtn.hovered ? Look.hover : "transparent"
                                    border.width: rmBtn.visualFocus ? 2 : 0
                                    border.color: Look.focusRing
                                }
                                contentItem: Glyph { anchors.centerIn: parent; name: "x"; size: 12; color: Look.textSecondary }
                            }
                        }
                    }
                }
            }
        }

        RowLayout {
            id: row
            width: parent.width
            spacing: 8

            RoundButton {
                id: attachBtn
                objectName: "attachButton"
                Layout.alignment: Qt.AlignBottom
                size: 44
                glyph: "plus"
                accessibleName: qsTr("Attach file")
                enabled: root.engine.selectedId !== ""
                onClicked: filePicker.open()
            }

            Rectangle {
                id: box
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignBottom
                // Six lines of text is the most the box grows to; it then scrolls inside.
                // The six-line height is measured, not guessed, so the box stops exactly where
                // six lines end and twenty lines stay put.
                readonly property real sixLines: measure.implicitHeight + area.topPadding + area.bottomPadding
                implicitHeight: Math.max(44, Math.min(scroll.inputHeight, sixLines))
                radius: 22
                color: Look.control

                C.ScrollView {
                    id: scroll
                    activeFocusOnTab: false
                    C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
                    C.ScrollBar.horizontal.policy: C.ScrollBar.AlwaysOff
                    // The full 44 px high, so the field is a whole touch target. The sides stand
                    // inside the 2 px focus ring; with the padding below the text is 18 px in.
                    anchors { fill: parent; leftMargin: 2; rightMargin: 2 }
                    property real inputHeight: area.implicitHeight
                    C.TextArea {
                        id: area
                        objectName: "composerInput"
                        wrapMode: TextEdit.Wrap
                        font.family: Look.family
                        font.pixelSize: Look.bodyLarge
                        color: Look.text
                        placeholderText: root.engine.selectedId === "" ? qsTr("Pick a conversation") : qsTr("Message %1").arg(root.engine.selectedName)
                        placeholderTextColor: Look.textTertiary
                        selectionColor: Look.selection
                        selectedTextColor: Look.text
                        leftPadding: 16; rightPadding: 16; topPadding: 10; bottomPadding: 10
                        verticalAlignment: TextEdit.AlignVCenter   // one line stands in the middle of the 44 px
                        background: null
                        enabled: root.engine.selectedId !== ""
                        Accessible.name: qsTr("Message")
                        Accessible.role: Accessible.EditableText
                        onTextChanged: {
                            if (root.engine.selectedId !== "" && root.engine.editingId === "") {
                                root.engine.setDraft(root.engine.selectedId, text)
                                if (text !== "") root.engine.noteTyping()
                            }
                            root.updateMentions()
                        }
                        onCursorPositionChanged: root.updateMentions()
                        Keys.onPressed: (e) => {
                            const popup = root.candidates.length > 0
                            if (popup && e.key === Qt.Key_Escape) { root.candidates = []; e.accepted = true; return }
                            if (!popup && e.key === Qt.Key_Escape) {
                                if (root.engine.editingId !== "") { root.engine.cancelEdit(); e.accepted = true; return }
                                if (root.engine.replyToId !== "") { root.engine.cancelReply(); e.accepted = true; return }
                            }
                            if (popup && e.key === Qt.Key_Down) { root.candidateIndex = Math.min(root.candidates.length - 1, root.candidateIndex + 1); e.accepted = true; return }
                            if (popup && e.key === Qt.Key_Up) { root.candidateIndex = Math.max(0, root.candidateIndex - 1); e.accepted = true; return }
                            if (popup && (e.key === Qt.Key_Return || e.key === Qt.Key_Enter || e.key === Qt.Key_Tab)) {
                                root.accept(root.candidates[root.candidateIndex]); e.accepted = true; return
                            }
                            // with no list of names open, Tab goes on to the send button
                            if (e.key === Qt.Key_Tab && !(e.modifiers & Qt.ShiftModifier)) {
                                root.sendButton.forceActiveFocus(); e.accepted = true; return
                            }
                            if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && !(e.modifiers & Qt.ShiftModifier)) {
                                root.submit(); e.accepted = true
                            }
                        }
                    }
                }

                // the focus ring, over the text so that scrolled lines never cover it
                Rectangle {
                    objectName: "fieldRing"
                    anchors.fill: parent
                    radius: box.radius
                    color: "transparent"
                    visible: area.activeFocus
                    border.width: 2
                    border.color: Look.focusRing
                }
            }

            RoundButton {
                id: sendBtn
                objectName: "sendButton"
                Layout.alignment: Qt.AlignBottom
                size: 44
                primary: true
                glyph: root.engine.editingId !== "" ? "check" : "arrow-up"
                accessibleName: root.engine.editingId !== "" ? qsTr("Save edit") : qsTr("Send message")
                enabled: root.engine.editingId !== ""
                    ? (area.text.trim() !== "" && root.engine.selectedId !== "")
                    : ((area.text.trim() !== "" || root.engine.hasReadyAttachments) && !root.engine.uploading && !root.engine.hasFailedAttachments && root.engine.selectedId !== "")
                onClicked: { root.submit(); root.focusInput() }
            }
        }
    }
}
