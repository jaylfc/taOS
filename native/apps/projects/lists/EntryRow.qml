// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One entry of a list: a done box and the text, struck through and marked "Done" when ticked off.
// Space ticks, Delete asks to remove it. F2, Enter or a double click opens the editor for in-place
// editing; the status and the category are words on chips that open a small list of choices. When the
// words and the original differ, a Show original button reveals the first words. Editing and choosing
// call the engine, which shows the change at once and puts the old value back if the controller refuses.
C.ItemDelegate {
    id: root
    required property var entry
    property bool narrow: false
    readonly property string entryText: entry.text !== undefined ? entry.text : ""
    readonly property string originalText: entry.originalText !== undefined ? entry.originalText : ""
    readonly property string status: entry.status !== undefined ? entry.status : "new"
    readonly property string category: entry.category !== undefined ? entry.category : ""
    readonly property bool done: entry.done === true
    readonly property bool pending: entry.pending === true
    readonly property bool showsOriginal: root.originalText !== "" && root.originalText !== root.entryText
    readonly property string statusString: root.statusWord(root.status)
    readonly property string categoryString: root.category !== "" ? root.category : qsTr("No category")
    /// The engine of the list, taken from the view that hosts this row.
    readonly property var engine: ListView.view ? ListView.view.engine : null
    signal tickRequested(bool done)
    signal removeAsked()
    /// The keyboard reached this row.
    signal focusTaken()
    onActiveFocusChanged: if (activeFocus) focusTaken()

    objectName: "entryRow-" + entry.id
    width: ListView.view ? ListView.view.width : implicitWidth
    padding: 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.ListItem
    Accessible.name: root.entryText + (root.done ? qsTr(", done") : qsTr(", open"))
                  + (root.showsOriginal ? qsTr(", has an original text") : "")
    Keys.onSpacePressed: if (!root.pending) root.tickRequested(!root.done)
    Keys.onDeletePressed: if (!root.pending) root.removeAsked()
    Keys.onReturnPressed: if (!root.pending) root.openEditor()
    Keys.onEnterPressed: if (!root.pending) root.openEditor()
    Keys.onPressed: function (event) { if (event.key === Qt.Key_F2 && !root.pending) { event.accepted = true; root.openEditor() } }
    onClicked: if (!root.pending) forceActiveFocus()
    onDoubleClicked: if (!root.pending) root.openEditor()

    /// The editor for this entry; it saves through the engine and closes itself.
    EntryDetails {
        id: entryEditor
        objectName: "entryEditor"
        entry: root.editingEntry
        listId: root.entry ? root.entry.listId : ""
        engine: root.engine
        narrow: root.narrow
        onEditClosed: { root.editingEntry = null }
    }
    property var editingEntry: null

    function openEditor() {
        if (root.pending || root.engine === null)
            return
        root.editingEntry = root.entry
        entryEditor.show()
    }

    function statusWord(s) {
        if (s === "new")
            return qsTr("new");
        if (s === "seen")
            return qsTr("seen");
        if (s === "actioned")
            return qsTr("actioned");
        if (s === "discuss")
            return qsTr("discuss");
        return s;
    }

    /// Save a change to this entry through the engine. The text it keeps is the one on screen.
    function saveEntry(text, status, category) {
        if (root.engine === null)
            return
        root.engine.setEntry(root.entry.id, text, status, category)
    }

    // The categories the chosen list already uses, offered by the category chip. The row does not
    // build the list; the view's engine hands it over with the entries.
    readonly property var usedCategories: root.engine && root.engine.categories ? root.engine.categories : []
    readonly property var categoryChoices: {
        var out = []
        if (root.category !== "" && !out.includes(root.category))
            out.push(root.category)
        for (var i = 0; i < root.usedCategories.length; ++i)
            if (!out.includes(root.usedCategories[i]))
                out.push(root.usedCategories[i])
        if (out.indexOf(qsTr("No category")) < 0)
            out.push(qsTr("No category"))
        return out
    }

    background: Rectangle {
        radius: Look.radiusControl
        color: root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
        Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: Look.hairline }
    }
    contentItem: ColumnLayout {
        id: content
        spacing: Look.space1
        width: ListView.view ? ListView.view.width : implicitWidth

        RowLayout {
            id: mainRow
            Layout.fillWidth: true
            spacing: Look.space2
            Item {
                Layout.leftMargin: Look.space1
                Layout.preferredWidth: root.narrow ? Look.minHit : 32
                Layout.preferredHeight: root.narrow ? Look.minHit : 32
                Rectangle {
                    anchors.centerIn: parent
                    width: 18; height: 18; radius: 5
                    color: root.done ? Look.accent : Look.field
                    border.width: 1
                    border.color: root.done ? Look.accent : Look.textTertiary
                    Glyph { anchors.centerIn: parent; name: "check"; size: 12; stroke: 2.6; color: Look.accentText; visible: root.done }
                }
                MouseArea {
                    objectName: "entryDone-" + root.entry.id
                    anchors.fill: parent
                    enabled: !root.pending
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.tickRequested(!root.done)
                    readonly property bool checked: root.done
                    Accessible.role: Accessible.CheckBox
                    Accessible.name: qsTr("Done: %1").arg(root.entryText)
                    Accessible.checked: root.done
                    Accessible.checkable: true
                    Accessible.onToggleAction: if (!root.pending) root.tickRequested(!root.done)
                }
            }
            TaosText {
                id: textLine
                Layout.fillWidth: true
                text: root.entryText
                font.pixelSize: Look.body
                font.strikeout: root.done
                color: root.done || root.pending ? Look.textTertiary : Look.text
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
            }
            TaosText {
                visible: root.done || root.pending
                text: root.pending ? qsTr("Adding...") : qsTr("Done")
                font.pixelSize: Look.small
                color: Look.textSecondary
            }
            // the status chip: a word, and a list of the four choices
            C.Button {
                id: statusChip
                objectName: "statusChip-" + root.entry.id
                enabled: !root.pending
                text: root.statusString
                font.pixelSize: Look.caption
                leftPadding: Look.space3; rightPadding: Look.space3
                topPadding: Look.space1; bottomPadding: Look.space1
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Status: %1, open a list to change it").arg(root.statusString)
                onClicked: root.statusOpen = !root.statusOpen
                background: Rectangle {
                    color: Look.field
                    border.width: 1
                    border.color: root.statusOpen ? Look.focusRing : Look.hairline
                }
            }
            // the category chip: the word, or "No category", and a list of the used categories
            C.Button {
                id: categoryChip
                objectName: "categoryChip-" + root.entry.id
                enabled: !root.pending
                text: root.categoryString
                font.pixelSize: Look.caption
                leftPadding: Look.space3; rightPadding: Look.space3
                topPadding: Look.space1; bottomPadding: Look.space1
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Category: %1, open a list to change it").arg(root.categoryString)
                onClicked: root.categoryOpen = !root.categoryOpen
                background: Rectangle {
                    color: Look.field
                    border.width: 1
                    border.color: root.categoryOpen ? Look.focusRing : Look.hairline
                }
            }
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "editEntryButton-" + root.entry.id
                visible: !root.pending
                variant: "ghost"
                glyph: "pencil"
                compact: !root.narrow
                Accessible.name: qsTr("Edit %1").arg(root.entryText)
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                Layout.minimumWidth: root.narrow ? Look.minHit : 0
                onClicked: root.openEditor()
            }
            TaosButton {
                objectName: "removeEntry-" + root.entry.id
                visible: !root.pending
                variant: "ghost"
                glyph: "trash"
                compact: !root.narrow
                Accessible.name: qsTr("Remove %1").arg(root.entryText)
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                Layout.minimumWidth: root.narrow ? Look.minHit : 0
                onClicked: root.removeAsked()
            }
        }

        // the status list, shown under the row while it is open
        ColumnLayout {
            id: statusList
            objectName: "statusMenu-" + root.entry.id
            visible: root.statusOpen && !root.pending
            Layout.fillWidth: true
            spacing: Look.space1
            Repeater {
                model: ["new", "seen", "actioned", "discuss"]
                delegate: C.Button {
                    objectName: "statusItem-" + root.entry.id + "-" + modelData
                    Layout.fillWidth: true
                    Layout.minimumHeight: Look.phoneRoom(Window.width) ? Look.minHit : 30
                    text: root.statusWord(modelData)
                    font.pixelSize: Look.body
                    Accessible.name: qsTr("Set status to %1").arg(root.statusWord(modelData))
                    onClicked: {
                        root.statusOpen = false
                        root.saveEntry(root.entryText, modelData, root.category)
                    }
                    background: Rectangle {
                        radius: Look.radiusControl
                        color: "transparent"
                        border.width: 1
                        border.color: Look.hairline
                    }
                }
            }
        }

        // the category list, shown under the row while it is open
        ColumnLayout {
            id: categoryList
            objectName: "categoryMenu-" + root.entry.id
            visible: root.categoryOpen && !root.pending
            Layout.fillWidth: true
            spacing: Look.space1
            Repeater {
                model: root.categoryChoices
                delegate: C.Button {
                    objectName: "categoryItem-" + root.entry.id + "-" + modelData
                    Layout.fillWidth: true
                    Layout.minimumHeight: Look.phoneRoom(Window.width) ? Look.minHit : 30
                    text: modelData
                    font.pixelSize: Look.body
                    Accessible.name: qsTr("Set category to %1").arg(modelData)
                    onClicked: {
                        root.categoryOpen = false
                        root.saveEntry(root.entryText, root.status, modelData)
                    }
                    background: Rectangle {
                        radius: Look.radiusControl
                        color: "transparent"
                        border.width: 1
                        border.color: Look.hairline
                    }
                }
            }
        }

        // the original text: a Show original button appears only when it differs, and reveals the words
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            visible: root.showsOriginal && !root.showingOriginal
            TaosButton {
                objectName: "originalButton-" + root.entry.id
                text: qsTr("Show original")
                variant: "ghost"
                compact: !root.narrow
                Accessible.name: qsTr("Show the original text of %1").arg(root.entryText)
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                onClicked: root.showingOriginal = true
            }
            Item { Layout.fillWidth: true }
        }
        TaosText {
            id: originalText
            objectName: "originalText-" + root.entry.id
            visible: root.showsOriginal && root.showingOriginal
            width: parent.width
            text: qsTr("Original: %1").arg(root.originalText)
            font.pixelSize: Look.small
            color: Look.textSecondary
            wrapMode: Text.Wrap
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Original text")
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            visible: root.showsOriginal && root.showingOriginal
            TaosButton {
                objectName: "originalHide-" + root.entry.id
                text: qsTr("Hide original")
                variant: "ghost"
                compact: !root.narrow
                Accessible.name: qsTr("Hide the original text of %1").arg(root.entryText)
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                onClicked: root.showingOriginal = false
            }
            Item { Layout.fillWidth: true }
        }
    }
    property bool statusOpen: false
    property bool categoryOpen: false
    property bool showingOriginal: false
}