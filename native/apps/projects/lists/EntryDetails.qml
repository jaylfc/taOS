// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One editor for an entry, or for renaming a list. The caller fills it with loadEntry or loadList each time it
// opens, so a cancelled choice is not still there the next time. It keeps those drafts across a refresh: nothing
// here is read off a live row, which is null while the editor is closed. Enter saves, Esc cancels. Save stays
// off while the text or the name is empty, and only the fields that differ are written.
C.Popup {
    id: root
    parent: C.Overlay.overlay
    property var engine: null
    property bool narrow: false
    property bool listMode: false
    property string listId: ""
    property string entryId: ""
    property string draftStatus: "new"
    property string openedText: ""
    property string openedStatus: "new"
    property string openedCategory: ""
    property string originalText: ""
    property bool dismissBecauseGone: false
    signal editClosed()

    objectName: "entryEditor"
    modal: true
    dim: true
    focus: true
    padding: Look.space4
    margins: 0
    width: root.narrow && parent ? parent.width : Math.min(420, (parent ? parent.width : 420) - 2 * Look.space4)
    x: root.narrow ? 0 : (parent ? Math.max(0, (parent.width - width) / 2) : 0)
    readonly property real keyboardLift: root.narrow && Qt.inputMethod.visible ? Qt.inputMethod.keyboardRectangle.height : 0
    y: root.narrow && parent ? Math.max(0, parent.height - height - root.keyboardLift)
                             : (parent ? Math.max(0, (parent.height - height) / 2) : 0)
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    C.Overlay.modal: Rectangle { color: Look.scrim }
    onOpened: textField.forceActiveFocus()
    onClosed: {
        if (root.dismissBecauseGone && root.engine)
            root.engine.showNote(root.listMode ? qsTr("That list is no longer there.") : qsTr("That entry is no longer there."))
        root.dismissBecauseGone = false
        root.editClosed()
    }
    // The popup itself is not an item the tests can see. This fills it, so its name and its place on
    // the screen are the editor's: a dialog in the middle, or a sheet along the bottom on a phone.
    background: Rectangle {
        objectName: root.objectName
        radius: root.narrow ? 16 : Look.radiusCard
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
    }

    readonly property bool canSave: textField.text.trim() !== ""
    readonly property bool showsOriginal: !root.listMode && root.originalText !== "" && root.originalText !== root.openedText
    readonly property var statusModel: [
        ({ value: "new", text: qsTr("new") }),
        ({ value: "seen", text: qsTr("seen") }),
        ({ value: "actioned", text: qsTr("actioned") }),
        ({ value: "discuss", text: qsTr("discuss") })
    ]

    function statusIndex(value) {
        for (let i = 0; i < root.statusModel.length; ++i)
            if (root.statusModel[i].value === value)
                return i
        return 0
    }

    function loadEntry(entry) {
        root.listMode = false
        root.entryId = entry && entry.id !== undefined ? entry.id : ""
        root.listId = entry && entry.listId !== undefined ? entry.listId : ""
        const text = entry && entry.text !== undefined ? entry.text : ""
        const status = entry && entry.status !== undefined && entry.status !== "" ? entry.status : "new"
        const category = entry && entry.category !== undefined && entry.category !== null ? String(entry.category) : ""
        textField.text = text
        categoryField.text = category
        root.draftStatus = status
        statusCombo.currentIndex = root.statusIndex(status)
        root.openedText = text.trim()
        root.openedStatus = status
        root.openedCategory = category.trim()
        root.originalText = entry && entry.originalText !== undefined ? entry.originalText : ""
        root.dismissBecauseGone = false
    }

    function loadList(row) {
        root.listMode = true
        root.listId = row && row.id !== undefined ? row.id : ""
        root.entryId = ""
        const title = row && row.title !== undefined ? row.title : ""
        textField.text = title
        categoryField.text = ""
        root.draftStatus = "new"
        statusCombo.currentIndex = 0
        root.openedText = title.trim()
        root.openedStatus = "new"
        root.openedCategory = ""
        root.originalText = ""
        root.dismissBecauseGone = false
    }

    function save() {
        if (!root.visible || !root.canSave || !root.engine)
            return
        if (root.listMode) {
            const name = textField.text.trim()
            if (name !== root.openedText)
                root.engine.renameList(root.listId, name)
        } else {
            const fields = ({})
            const text = textField.text.trim()
            const category = categoryField.text.trim()
            if (text !== root.openedText)
                fields.text = text
            if (root.draftStatus !== root.openedStatus)
                fields.status = root.draftStatus
            if (category !== root.openedCategory)
                fields.category = category
            if (Object.keys(fields).length === 0) {
                root.close()
                return
            }
            root.engine.setEntry(root.entryId, fields)
        }
        root.close()
    }

    function cancel() {
        if (root.visible)
            root.close()
    }

    component FieldLabel: TaosText {
        Layout.topMargin: Look.space1
        Layout.bottomMargin: -Look.space2
        font.pixelSize: Look.small
        color: Look.textSecondary
    }

    contentItem: ColumnLayout {
        spacing: Look.space3
        TaosText {
            objectName: "editDetailsHeading"
            text: root.listMode ? qsTr("Rename list") : qsTr("Edit entry")
            font.pixelSize: Look.title
            font.weight: Font.DemiBold
            color: Look.text
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        TaosField {
            id: textField
            objectName: root.listMode ? "editListField" : "editEntryField"
            Layout.fillWidth: true
            implicitHeight: root.narrow ? Look.minHit : 32
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            placeholderText: root.listMode ? qsTr("List name") : qsTr("Entry text")
            accessibleName: root.listMode ? qsTr("List name") : qsTr("Entry text")
            onAccepted: root.save()
            Keys.onEscapePressed: root.cancel()
        }
        FieldLabel { visible: !root.listMode; text: qsTr("Status") }
        TaosCombo {
            id: statusCombo
            objectName: "editStatusCombo"
            visible: !root.listMode
            Layout.fillWidth: true
            implicitHeight: root.narrow ? Look.minHit : 32
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            accessibleName: qsTr("Status")
            textRole: "text"
            valueRole: "value"
            model: root.statusModel
            onActivated: function (index) { root.draftStatus = root.statusModel[index].value }
            Keys.onEscapePressed: root.cancel()
        }
        FieldLabel { visible: !root.listMode; text: qsTr("Category") }
        TaosField {
            id: categoryField
            objectName: "editCategoryField"
            visible: !root.listMode
            Layout.fillWidth: true
            implicitHeight: root.narrow ? Look.minHit : 32
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            placeholderText: qsTr("No category")
            accessibleName: qsTr("Category")
            onAccepted: root.save()
            Keys.onEscapePressed: root.cancel()
        }
        TaosText {
            visible: root.showsOriginal
            Layout.fillWidth: true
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
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "editCancelButton"
                text: qsTr("Cancel")
                implicitHeight: root.narrow ? Look.minHit : 34
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                Layout.minimumWidth: root.narrow ? Look.minHit : 0
                onClicked: root.cancel()
            }
            TaosButton {
                objectName: "editSaveButton"
                text: qsTr("Save")
                variant: "primary"
                enabled: root.canSave
                implicitHeight: root.narrow ? Look.minHit : 34
                Layout.minimumHeight: root.narrow ? Look.minHit : 0
                Layout.minimumWidth: root.narrow ? Look.minHit : 0
                onClicked: root.save()
            }
        }
    }
}
