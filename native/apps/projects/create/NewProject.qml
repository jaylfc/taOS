// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// "New project": a name, a short name made from it, and a description. A dialog on a desktop; on a phone a
// full sheet with Cancel and Create at the top, where the on-screen keyboard cannot cover them. It stays open,
// with everything typed, until the controller has said yes.
C.Popup {
    id: root
    property bool sheet: false
    /// The project exists (the controller's row).
    signal created(var project)

    objectName: "newProjectDialog"
    modal: true
    dim: true
    focus: true
    padding: 0
    width: parent ? (sheet ? parent.width : Math.min(480, parent.width - 2 * Look.space5)) : 480
    // never past the window's edge: in a low window the fields scroll and Create stays in sight
    height: !parent ? implicitHeight : sheet ? parent.height : Math.min(implicitHeight, parent.height - 2 * Look.space5)
    x: sheet || !parent ? 0 : Math.round((parent.width - width) / 2)
    y: sheet || !parent ? 0 : Math.max(Look.space5, Math.round((parent.height - height) / 3))
    // a click beside the dialog would throw away what was typed
    closePolicy: form.busy ? C.Popup.NoAutoClose : C.Popup.CloseOnEscape
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle {
        radius: root.sheet ? 0 : Look.radiusCard
        color: Look.ground
        border.width: root.sheet ? 0 : 1
        border.color: Look.hairline
    }
    onAboutToShow: form.reset()
    onOpened: nameField.forceActiveFocus()
    // nothing typed is kept, and an answer still on its way is dropped (sign-out closes the form this way)
    onClosed: form.reset()

    CreateEngine {
        id: form
        objectName: "createEngine"
        onCreated: (project) => { root.close(); root.created(project) }
        // typing into a field breaks a plain binding, so the values are put back by hand
        onNameChanged: if (nameField.text !== name) nameField.text = name
        onSlugChanged: if (slugField.text !== slug) {
            const at = slugField.cursorPosition
            slugField.text = slug
            slugField.cursorPosition = Math.min(at, slug.length)
        }
        onDescriptionChanged: if (aboutField.text !== description) aboutField.text = description
    }
    component Heading: TaosText {
        text: qsTr("New project")
        font.pixelSize: root.sheet ? Look.cardTitle : Look.heading
        font.weight: Font.DemiBold
        Accessible.ignored: false
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }
    function take(field, value) {
        if (field === slugField) form.slug = value
        else form.name = value
        field.forceActiveFocus()
    }

    contentItem: FocusScope {
        implicitHeight: column.implicitHeight
        Accessible.role: Accessible.Dialog
        Accessible.name: qsTr("New project")
        GridLayout {
            id: column
            anchors.fill: parent
            columns: 1
            rowSpacing: 0

            // Cancel and Create, once: the top bar of a phone's sheet, the foot of a desktop's dialog
            Item {
                Layout.row: root.sheet ? 0 : 2
                Layout.fillWidth: true
                implicitHeight: root.sheet ? 56 : createButton.implicitHeight + Look.space5
                TaosButton {
                    id: cancelButton
                    objectName: "cancelProject"
                    x: root.sheet ? Look.space2 : createButton.x - width - Look.space2
                    y: createButton.y
                    implicitHeight: root.sheet ? Look.minHit : 34
                    text: qsTr("Cancel")
                    variant: "ghost"
                    enabled: !form.busy
                    KeyNavigation.tab: createButton.enabled ? createButton : nameField
                    onClicked: root.close()
                }
                Heading {
                    visible: root.sheet
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: createButton.y + (createButton.height - height) / 2
                }
                TaosButton {
                    id: createButton
                    objectName: "createProject"
                    x: parent.width - width - (root.sheet ? Look.space3 : Look.space5)
                    y: root.sheet ? (parent.height - height) / 2 : 0
                    implicitHeight: root.sheet ? Look.minHit : 34
                    text: form.busy ? qsTr("Creating\u2026") : qsTr("Create")
                    accessibleName: form.busy ? qsTr("Creating the project") : qsTr("Create project")
                    variant: "primary"
                    enabled: form.canSubmit
                    onClicked: form.submit()
                }
                Rectangle { visible: root.sheet; anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.hairline }
            }
            Heading { visible: !root.sheet; Layout.row: 0; Layout.margins: Look.space5; Layout.bottomMargin: 0 }

            Flickable {
                id: flick
                Layout.row: 1
                Layout.fillWidth: true
                Layout.fillHeight: true
                implicitHeight: fields.implicitHeight + 2 * fields.y
                contentHeight: implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ColumnLayout {
                    id: fields
                    x: root.sheet ? Look.space4 : Look.space5
                    y: Look.space4
                    width: flick.width - 2 * x
                    spacing: Look.space4

                    FormField {
                        Layout.fillWidth: true
                        label: qsTr("Name")
                        error: form.nameError
                        errorName: "projectNameError"
                        suggestions: form.nameSuggestions
                        onPicked: (value) => root.take(nameField, value)
                        TaosField {
                            id: nameField
                            objectName: "projectName"
                            invalid: form.nameError !== ""
                            Layout.fillWidth: true
                            implicitHeight: root.sheet ? Look.minHit : 34
                            readOnly: form.busy
                            placeholderText: qsTr("For example, Website redesign")
                            accessibleName: qsTr("Name")
                            onTextChanged: form.name = text
                            onAccepted: form.submit()
                        }
                    }
                    FormField {
                        Layout.fillWidth: true
                        label: qsTr("Short name")
                        help: qsTr("Used in links and for the project's folder. It cannot be changed later.")
                        error: form.slugError
                        errorName: "projectSlugError"
                        suggestions: form.slugSuggestions
                        onPicked: (value) => root.take(slugField, value)
                        TaosField {
                            id: slugField
                            objectName: "projectSlug"
                            invalid: form.slugError !== ""
                            Layout.fillWidth: true
                            implicitHeight: root.sheet ? Look.minHit : 34
                            readOnly: form.busy
                            maximumLength: 63
                            inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
                            placeholderText: qsTr("website-redesign")
                            accessibleName: qsTr("Short name")
                            onTextEdited: form.slug = text
                            onAccepted: form.submit()
                        }
                    }
                    FormField {
                        Layout.fillWidth: true
                        label: qsTr("Description (optional)")
                        TaosArea {
                            id: aboutField
                            objectName: "projectDescription"
                            Layout.fillWidth: true
                            rows: 3
                            placeholderText: qsTr("What is this project for?")
                            accessibleName: qsTr("Description, optional")
                            onEdited: form.description = text
                        }
                    }
                    RowLayout {
                        visible: form.formError !== ""
                        Layout.fillWidth: true
                        spacing: Look.space2
                        Glyph { Layout.alignment: Qt.AlignTop; Layout.topMargin: 2; name: "alert"; size: 16; stroke: 2; color: Look.danger }
                        TaosText {
                            objectName: "projectFormError"
                            Layout.fillWidth: true
                            text: form.formError
                            wrapMode: Text.WordWrap
                            Accessible.ignored: false
                            Accessible.role: Accessible.AlertMessage
                            Accessible.name: text
                        }
                    }
                }
            }
        }
    }
}
