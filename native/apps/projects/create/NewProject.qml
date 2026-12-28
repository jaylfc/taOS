// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// "New project": a name, a short name made from it, and a description. A dialog on a desktop; on a phone a
// full sheet with Cancel and Create at the top, where the on-screen keyboard cannot cover them. It stays open,
// with everything typed, until the controller has said yes. "Add elements" leads to an optional second step:
// parts of the project, sent once the project is made. If one of those is refused the form stays, with "Try
// again" for the rows that are missing and "Open project" to leave it there.
C.Popup {
    id: root
    property bool sheet: false
    property int step: 1
    /// The controller's row, once step two has made the project and before the form is left.
    property var made: null
    readonly property bool working: form.busy || rowsToSend.busy
    readonly property bool canCreate: !working && (made !== null || (form.canSubmit && (step === 1 || rowsToSend.canSend)))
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
    // once the project exists, leaving the form opens it (Escape is handled below)
    closePolicy: working || made !== null ? C.Popup.NoAutoClose : C.Popup.CloseOnEscape
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle {
        radius: root.sheet ? 0 : Look.radiusCard
        color: Look.ground
        border.width: root.sheet ? 0 : 1
        border.color: Look.hairline
    }
    function clear() {
        form.reset()
        rowsToSend.reset()
        root.made = null
        root.step = 1
    }
    function openProject() {
        const project = root.made
        root.close()
        root.created(project)
    }
    function primary() {
        if (!root.canCreate)
            return
        if (root.made !== null)
            rowsToSend.send(root.made.id)
        else
            form.submit()
    }
    function addElements() {
        root.step = 2
        if (rowsToSend.count === 0)
            step2.addRow()
        else
            step2.focusRow(0)
    }
    onAboutToShow: root.clear()
    onOpened: nameField.forceActiveFocus()
    // nothing typed is kept, and an answer still on its way is dropped (sign-out closes the form this way)
    onClosed: root.clear()

    CreateEngine {
        id: form
        objectName: "createEngine"
        onCreated: (project) => {
            root.made = project
            if (root.step === 2)
                rowsToSend.send(project.id)
            else
                root.openProject()
        }
        // a refusal is shown at its field, which is in step one
        onStateChanged: if (root.step === 2 && !busy && (nameError !== "" || slugError !== "" || formError !== "")) {
            root.step = 1
            nameField.forceActiveFocus()
        }
        // typing into a field breaks a plain binding, so the values are put back by hand
        onNameChanged: if (nameField.text !== name) nameField.text = name
        onSlugChanged: if (slugField.text !== slug) {
            const at = slugField.cursorPosition
            slugField.text = slug
            slugField.cursorPosition = Math.min(at, slug.length)
        }
        onDescriptionChanged: if (aboutField.text !== description) aboutField.text = description
    }
    CreateElements {
        id: rowsToSend
        objectName: "createElements"
        onAllSent: root.openProject()
    }
    component Heading: TaosText {
        text: root.step === 1 ? qsTr("New project") : qsTr("Add elements")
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
        Accessible.name: root.step === 1 ? qsTr("New project") : qsTr("Add elements")
        Keys.onEscapePressed: (event) => {
            if (root.made !== null && !root.working)
                root.openProject()
            else
                event.accepted = false
        }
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
                    text: root.made !== null ? (root.sheet ? qsTr("Open") : qsTr("Open project"))
                                             : root.step === 2 ? qsTr("Back") : qsTr("Cancel")
                    accessibleName: root.made !== null ? qsTr("Open project") : text
                    variant: "ghost"
                    enabled: !root.working
                    KeyNavigation.tab: createButton.enabled ? createButton : root.step === 1 ? nameField : null
                    onClicked: {
                        if (root.made !== null) {
                            root.openProject()
                        } else if (root.step === 2) {
                            root.step = 1
                            nameField.forceActiveFocus()
                        } else {
                            root.close()
                        }
                    }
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
                    text: root.working ? qsTr("Creating\u2026") : root.made !== null ? qsTr("Try again")
                          : root.step === 2 && !root.sheet ? qsTr("Create project & elements") : qsTr("Create")
                    accessibleName: root.working ? qsTr("Creating the project") : root.made !== null ? qsTr("Try again")
                                    : root.step === 2 ? qsTr("Create project and elements") : qsTr("Create project")
                    variant: "primary"
                    enabled: root.canCreate
                    onClicked: root.primary()
                }
                Rectangle { visible: root.sheet; anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.hairline }
            }
            Heading { visible: !root.sheet; Layout.row: 0; Layout.margins: Look.space5; Layout.bottomMargin: 0 }

            Flickable {
                id: flick
                Layout.row: 1
                Layout.fillWidth: true
                Layout.fillHeight: true
                readonly property Item page: root.step === 1 ? fields : step2
                implicitHeight: page.implicitHeight + 2 * fields.y
                contentHeight: implicitHeight
                onPageChanged: contentY = 0
                function reveal(item) {
                    const top = item.mapToItem(contentItem, 0, 0).y
                    if (top < contentY)
                        contentY = Math.max(0, top - Look.space2)
                    else if (top + item.height > contentY + height)
                        contentY = Math.min(contentHeight - height, top + item.height - height + Look.space2)
                }
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ColumnLayout {
                    id: fields
                    visible: root.step === 1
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
                    TaosButton {
                        objectName: "addElements"
                        implicitHeight: root.sheet ? Look.minHit : 34
                        glyph: "plus"
                        text: qsTr("Add elements")
                        enabled: form.canSubmit
                        onClicked: root.addElements()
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
                ElementsStep {
                    id: step2
                    visible: root.step === 2
                    x: fields.x
                    y: fields.y
                    width: fields.width
                    elements: rowsToSend
                    sheet: root.sheet
                    locked: root.made !== null
                    onReveal: (item) => Qt.callLater(flick.reveal, item)
                }
            }
        }
    }
}
