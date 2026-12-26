// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls 1.0 as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// "New project": a name, a short name made from it, and a description.
// A dialog on a desktop; on a phone a full sheet with Cancel and Create at the top.
// It stays open, with everything typed, until the controller has said yes.
C.Popup {
    id: root
    property bool sheet: false
    property int step: 1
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
        ColumnLayout {
            id: column
            anchors.fill: parent
            spacing: Look.space4

            // Step 1: name, short name, description
            RowLayout {
                id: step1
                visible: root.step === 1
                spacing: Look.space4

                // Name field
                ColumnLayout {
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
                            Layout.fillWidth: true
                            implicitHeight: root.sheet ? Look.minHit : 34
                            readOnly: form.busy
                            placeholderText: qsTr("For example, Website redesign")
                            accessibleName: qsTr("Name")
                            onTextChanged: form.name = text
                            onAccepted: form.submit()
                        }
                    }
                }

                // Short name field (read-only, made from name)
                ColumnLayout {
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
                }

                // Description field
                ColumnLayout {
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
                }
            }

            // Step 2: element rows
            ColumnLayout {
                id: step2
                visible: root.step === 2
                spacing: Look.space4

                // Error display at top
                C.RowLayout {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    C.Text {
                        objectName: "elementFormError"
                        Layout.fillWidth: true
                        text: elements.formError
                        wrapMode: Text.WordWrap
                        Accessible.ignored: false
                        Accessible.role: Accessible.AlertMessage
                        Accessible.name: qsTr("Element form error")
                    }
                    visible: !elements.formError.isEmpty()
                }

                // Rows area
                C.ColumnLayout {
                    id: rowsLayout
                    anchors.fill: parent
                    anchors margins: Look.space4
                    spacing: Look.space4

                    // Rows are populated dynamically by CreateElements QObject
                }

                // "Add another" button at the bottom
                C.RowLayout {
                    id: addLayout
                    anchors.bottom: parent.bottom
                    anchors.centerIn: true
                    spacing: Look.space2
                    C.Button {
                        text: qsTr("Add another element")
                        onClicked: elements.addRow(qsTr(""))
                        enabled: !elements.busy
                    }
                    C.Button {
                        text: qsTr("Remove")
                        visible: elements.rowCount > 0
                        onClicked: elements.removeRow(elements.rowCount - 1)
                        enabled: !elements.busy
                    }
                }
            }

            // Top bar: Cancel, Add elements, and Create/Next buttons
            C.RowLayout {
                id: buttonBar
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
                TaosButton {
                    id: backButton
                    objectName: "backButton"
                    x: root.sheet ? Look.space2 : cancelButton.x - width - Look.space2
                    y: createButton.y
                    implicitHeight: root.sheet ? Look.minHit : 34
                    text: qsTr("Back")
                    variant: "ghost"
                    enabled: root.step === 2 && !form.busy
                    KeyNavigation.tab: root.step === 2 ? createButton : nameField
                    onClicked: {
                        root.step = 1;
                    }
                    visible: root.step === 2
                }
                TaosButton {
                    id: addElementsButton
                    objectName: "addElements"
                    x: parent.width - width - (root.sheet ? Look.space3 : Look.space5 * 2)
                    y: createButton.y
                    implicitHeight: root.sheet ? Look.minHit : 34
                    text: qsTr("Add elements")
                    variant: "ghost"
                    enabled: root.step === 1 && form.canSubmit && !form.busy
                    onClicked: {
                        root.step = 2;
                    }
                    visible: root.step === 1
                }
                TaosButton {
                    id: createButton
                    objectName: "createProject"
                    x: parent.width - width - (root.sheet ? Look.space3 : Look.space5)
                    y: root.sheet ? (parent.height - height) / 2 : 0
                    implicitHeight: root.sheet ? Look.minHit : 34
                    text: form.busy ? qsTr("Creating\u2026") : (root.step === 1 ? qsTr("Create") : qsTr("Create project & elements"))
                    accessibleName: form.busy ? qsTr("Creating the project") : (root.step === 1 ? qsTr("Create project") : qsTr("Create project & elements"))
                    variant: "primary"
                    enabled: form.canSubmit && (root.step !== 2 || elements.rowCount > 0)
                    onClicked: {
                        if (root.step === 1) {
                            form.submit();
                        } else {
                            // Create project and elements
                            if (form.canSubmit) {
                                form.busy = true;
                                Q_EMIT stateChanged();
                                // First create the project, then elements
                                elements.submit(form.name, form.slug, form.description);
                            }
                        }
                    }
                }
                Rectangle { visible: root.sheet; anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.hairline }
            }

            // While busy, show progress overlay
            C.ProgressBar {
                visible: form.busy
                anchors.centerIn: parent
                C.Overlay.modal: Rectangle { color: Look.scrim }
                C.Text { text: qsTr("Creating..."); anchors.centerIn: parent }
            }
        }
    }
}