// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One entry being edited, or a list being renamed, in a dialog above the page. Enter saves, Esc cancels.
// For an entry it shows the words, the status as a word (new, seen, actioned, discuss), the category as
// text offering the ones already used, and the original text when it differs. The engine shows the change
// at once and puts the old value back if the controller refuses it, and says so in one line.
// The caller sets `entry` (null to rename a list), `listId`, `engine` and `open`; the dialog closes itself
// on a save or a cancel and emits editClosed().
Popup {
    id: root
    property var entry: null          // null: rename the list; otherwise the entry object
    required property string listId
    property var engine: null
    property bool narrow: false
    property bool listMode: false

    signal editClosed()

    readonly property bool isList: root.listMode || root.entry === null || root.entry === undefined
                                    || root.entry.id === "" || root.entry.text === undefined
    readonly property string draftText: textField.text
    property string _statusDraft: root.isList ? "" : (root.entry.status !== undefined ? root.entry.status : "new")
    readonly property string draftStatus: root.isList ? "" : root._statusDraft
    readonly property string draftCategory: categoryField.text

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

    function show() { root.open() }

    function save() {
        if (!root.visible)
            return
        if (root.isList) {
            root.engine.renameList(root.listId, root.draftText)
        } else {
            root.engine.setEntry(root.entry.id, root.draftText, root.draftStatus, root.draftCategory)
        }
        root.close()
    }

    function cancel() {
        if (!root.visible)
            return
        root.close()
    }

    onClosed: root.editClosed()

    objectName: "entryEditor"
    modal: true
    focus: true
    margins: Qt.platform.os === "android" ? 0 : Look.space3
    width: Math.min(420, (parent ? parent.width : 420) - 2 * (root.narrow ? 0 : Look.space4))
    // on a phone the dialog is a bottom sheet that reaches the floor
    y: root.narrow ? parent.height - implicitHeight - Look.space3 : Math.max(0, (parent.height - implicitHeight) / 2)
    padding: 0
    closePolicy: Popup.AutoClose
    onOpened: textField.forceActiveFocus()
    background: Rectangle {
        radius: Look.radiusCard
        color: Look.card
        border.width: 1
        border.color: Look.hairline
    }
    ColumnLayout {
        id: col
        width: root.width
        spacing: Look.space2
        anchors.margins: Look.space3

            TaosText {
                id: heading
                objectName: "editDetailsHeading"
                text: root.isList ? qsTr("Rename list") : qsTr("Edit entry")
                font.pixelSize: Look.title
                font.weight: Font.DemiBold
                color: Look.text
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }

            TaosField {
                id: textField
                objectName: root.isList ? "editListField" : "editEntryField"
                Layout.fillWidth: true
                Layout.minimumHeight: Look.minHit
                placeholderText: root.isList ? qsTr("List name") : qsTr("Entry text")
                accessibleName: root.isList ? qsTr("List name") : qsTr("Entry text")
                text: root.isList ? (root.entry && root.entry.title !== undefined ? root.entry.title : "")
                                 : (root.entry.text !== undefined ? root.entry.text : "")
                onAccepted: root.save()
                Keys.onEscapePressed: root.cancel()
            }

            TaosCombo {
                id: statusCombo
                objectName: root.isList ? "editListStatusCombo" : "editStatusCombo"
                visible: !root.isList
                Layout.fillWidth: true
                Layout.minimumHeight: Look.minHit
                accessibleName: qsTr("Status")
                textRole: "text"
                valueRole: "value"
                model: statusModel
                currentIndex: statusIndex(root._statusDraft)
                onActivated: function (index) { root._statusDraft = statusModel[index].value }
                Keys.onEscapePressed: root.cancel()
            }

            TaosField {
                id: categoryField
                objectName: root.isList ? "editListCategoryField" : "editCategoryField"
                visible: !root.isList
                Layout.fillWidth: true
                Layout.minimumHeight: Look.minHit
                placeholderText: qsTr("Category (optional)")
                accessibleName: qsTr("Category")
                text: root.draftCategory
                onAccepted: root.save()
                Keys.onEscapePressed: root.cancel()
            }

            TaosText {
                id: originalLine
                visible: !root.isList && root.showsOriginal
                width: col.width
                text: !root.isList && root.entry.originalText !== undefined ? qsTr("Original: %1").arg(root.entry.originalText) : ""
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
                    Layout.minimumHeight: Look.minHit
                    onClicked: root.cancel()
                }
                TaosButton {
                    objectName: "editSaveButton"
                    text: qsTr("Save")
                    variant: "primary"
                    Layout.minimumHeight: Look.minHit
                    onClicked: root.save()
                }
            }
        }

    readonly property bool showsOriginal: !root.isList && root.entry !== null && root.entry !== undefined
                                    && root.entry.originalText !== undefined && root.entry.originalText !== ""
                                    && root.entry.originalText !== root.entry.text

    readonly property var statusModel: [
        ({ value: "new", text: qsTr("new") }),
        ({ value: "seen", text: qsTr("seen") }),
        ({ value: "actioned", text: qsTr("actioned") }),
        ({ value: "discuss", text: qsTr("discuss") })
    ]

    function statusIndex(value) {
        for (var i = 0; i < statusModel.length; ++i)
            if (statusModel[i].value === value)
                return i
        return 0
    }
}