// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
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
    // The row is the whole composer: its own height plus the room below the row (24 desktop,
    // 12 on a phone). The sides of the row come from its x and width, so the Item stays
    // symmetric with what it draws.
    implicitHeight: row.implicitHeight + (narrow ? 12 : 24)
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
        if (area.text.trim() === "") return
        engine.send(area.text)
        area.text = ""
        candidates = []
    }

    Connections {
        target: root.engine
        function onSelectedChanged() { root.loadDraft(); root.focusOnOpen() }
    }

    // mention popup, above the field
    Rectangle {
        id: pop
        objectName: "mentionPopup"
        visible: root.candidates.length > 0
        x: row.x + box.x
        width: Math.min(260, box.width)
        // a phone gives each suggestion a full target
        readonly property int rowHeight: Look.phoneRoom(Window.width) ? Look.minHit : 28
        height: pl.count * rowHeight + 8
        y: row.y - height - 2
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

    RowLayout {
        id: row
        x: root.narrow ? 12 : 36
        y: 0
        width: parent.width - (root.narrow ? 24 : 72)
        spacing: 8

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
                        if (root.engine.selectedId !== "") {
                            root.engine.setDraft(root.engine.selectedId, text)
                            if (text !== "") root.engine.noteTyping()
                        }
                        root.updateMentions()
                    }
                    onCursorPositionChanged: root.updateMentions()
                    Keys.onPressed: (e) => {
                        const popup = root.candidates.length > 0
                        if (popup && e.key === Qt.Key_Escape) { root.candidates = []; e.accepted = true; return }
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
            glyph: "arrow-up"
            accessibleName: qsTr("Send message")
            enabled: area.text.trim() !== "" && root.engine.selectedId !== ""
            onClicked: { root.submit(); root.focusInput() }
        }
    }
}
