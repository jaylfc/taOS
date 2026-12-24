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
    readonly property bool narrow: Look.phoneRoom(Window.width)
    implicitHeight: row.implicitHeight + (narrow ? 12 : 24)
    objectName: "composer"

    property var candidates: []
    property int candidateIndex: 0

    function focusInput() { area.forceActiveFocus() }
    function focusOnOpen() {
        if (!Look.phoneRoom(Window.width))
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
        x: box.x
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
            readonly property real sixLines: Math.ceil(area.fontMetrics.lineSpacing) * 5 + Math.ceil(area.fontMetrics.height) + 22
            implicitHeight: Math.max(44, Math.min(scroll.inputHeight + 22, sixLines))
            radius: 22
            color: Look.control
            border.width: area.activeFocus ? 2 : 0
            border.color: Look.focusRing

            C.ScrollView {
                id: scroll
                C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
                C.ScrollBar.horizontal.policy: C.ScrollBar.AlwaysOff
                anchors { fill: parent; leftMargin: 6; rightMargin: 6; topMargin: 1; bottomMargin: 1 }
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
                    leftPadding: 12; rightPadding: 12; topPadding: 10; bottomPadding: 10
                    background: null
                    enabled: root.engine.selectedId !== ""
                    Accessible.name: qsTr("Message")
                    Accessible.role: Accessible.EditableText
                    property FontMetrics fontMetrics: FontMetrics { font: area.font }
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
                        if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && !(e.modifiers & Qt.ShiftModifier)) {
                            root.submit(); e.accepted = true
                        }
                    }
                }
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
