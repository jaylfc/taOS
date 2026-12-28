// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import QtQuick.Window
import Taos.Apps 1.0
import Taos.Projects 1.0
import "."

// Project settings: name, description, archive, delete, and archived projects.
Item {
    id: root
    required property var context
    required property var board
    required property bool narrow
    required property bool mid
    required property bool active
    required property var startupArgs
    objectName: "settingsTab"

    readonly property int edge: narrow ? Look.space4 : Look.space6
    readonly property int columnWidth: Math.min(width - 2 * edge, Look.readWidth)

    SettingsEngine {
        id: settings
        objectName: "settingsEngine"
        projectId: root.context ? root.context.projectId : ""
        active: root.active
        onProjectSaved: root.listChanged()
        onProjectUnarchived: root.listChanged()
        onProjectArchived: (id) => root.board.leaveProject(id)
        onProjectDeleted: (id) => root.board.leaveProject(id)
    }
    // the sidebar, the header and the other tabs show the project too
    function listChanged() {
        root.board.reloadProjects()
        root.context.refresh()
    }
    Connections {
        target: settings
        function onFieldsChanged() { root.syncFields() }
        function onProjectChanged() { root.syncFields() }
        function onProjectIdChanged() { root.syncFields() }
    }
    property bool syncing: false
    function syncFields() {
        syncing = true
        if (nameField.text !== settings.name) nameField.text = settings.name
        if (descriptionField.text !== settings.description) descriptionField.text = settings.description
        syncing = false
    }

    // Scroll the page so the child with `objectName === name` is centred in the viewport.
    function revealItem(name) {
        const flick = findScrollable(settingsScroll)
        const target = findNamed(settingsScroll.contentItem, name)
        if (!flick || !target)
            return
        const wantY = flick.mapToItem(null, 0, 0).y + flick.height / 2 - target.height / 2
        flick.contentY = Math.max(0, Math.min(flick.contentY + target.mapToItem(null, 0, 0).y - wantY, flick.contentHeight - flick.height))
    }
    function findScrollable(parent) {
        if (typeof parent.contentY !== "undefined")
            return parent
        for (let i = 0; i < parent.children.length; ++i) {
            const found = findScrollable(parent.children[i])
            if (found)
                return found
        }
        return null
    }
    function findNamed(parent, name) {
        if (parent.objectName === name)
            return parent
        for (let i = 0; i < parent.children.length; ++i) {
            const found = findNamed(parent.children[i], name)
            if (found)
                return found
        }
        return null
    }

    property string copied: ""   // which value was copied just now
    Timer { id: copiedTimer; interval: 2000; onTriggered: root.copied = "" }
    function copyValue(value, which, words) {
        copyHelper.text = value
        copyHelper.selectAll()
        copyHelper.copy()
        copyHelper.deselect()
        copied = which
        copiedTimer.restart()
        settingsScroll.Accessible.announce(words)
    }

    C.ScrollView {
        id: settingsScroll
        objectName: "settingsScroll"
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true

        ColumnLayout {
            width: Math.max(0, parent.width)
            spacing: 0

            ColumnLayout {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: root.columnWidth
                Layout.maximumWidth: root.columnWidth
                Layout.topMargin: root.edge
                Layout.bottomMargin: root.edge
                spacing: Look.space5

                TaosText {
                    text: qsTr("Settings")
                    font.pixelSize: Look.pageTitle
                    font.weight: Font.DemiBold
                    color: Look.text
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }

                // loading
                Column {
                    visible: settings.state === "loading"
                    spacing: Look.space3
                    Layout.fillWidth: true
                    Repeater {
                        model: 4
                        delegate: Skeleton { width: root.columnWidth; height: 44 }
                    }
                }

                // error
                ColumnLayout {
                    visible: settings.state === "error"
                    spacing: Look.space3
                    Layout.fillWidth: true
                    EmptyState {
                        Layout.fillWidth: true
                        glyph: "alert"
                        title: qsTr("Could not load project settings")
                        detail: settings.errorText
                    }
                    TaosButton {
                        objectName: "settingsRetryButton"
                        text: qsTr("Try again")
                        Layout.minimumHeight: Look.minHit
                        onClicked: settings.refresh()
                    }
                }

                // form
                ColumnLayout {
                    visible: settings.state === "ready"
                    Layout.fillWidth: true
                    spacing: Look.space5

                    Rectangle {
                        Layout.fillWidth: true
                        radius: Look.radiusCard
                        color: Look.card
                        border.width: 1
                        border.color: Look.hairline
                        implicitHeight: formCol.implicitHeight + 2 * Look.space5

                        ColumnLayout {
                            id: formCol
                            anchors.fill: parent
                            anchors.margins: Look.space5
                            spacing: Look.space4

                            TaosText {
                                text: qsTr("Project details")
                                font.pixelSize: Look.cardTitle
                                font.weight: Font.DemiBold
                                color: Look.text
                            }

                            FormField {
                                Layout.fillWidth: true
                                label: qsTr("Name")
                                error: settings.nameError
                                errorName: "settingsNameError"
                                suggestions: settings.nameSuggestions
                                onPicked: (value) => settings.name = value
                                TaosField {
                                    id: nameField
                                    objectName: "projectNameField"
                                    Layout.fillWidth: true
                                    implicitHeight: Look.minHit
                                    accessibleName: qsTr("Project name")
                                    KeyNavigation.tab: descriptionField
                                    onTextChanged: if (!root.syncing) settings.name = text
                                    Component.onCompleted: text = settings.name
                                }
                            }

                            FormField {
                                Layout.fillWidth: true
                                label: qsTr("Description")
                                error: settings.descriptionError
                                errorName: "settingsDescriptionError"
                                TaosArea {
                                    id: descriptionField
                                    objectName: "projectDescriptionField"
                                    Layout.fillWidth: true
                                    rows: 4
                                    accessibleName: qsTr("Project description")
                                    onEdited: if (!root.syncing) settings.description = text
                                    Component.onCompleted: text = settings.description
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Look.space3
                                TaosButton {
                                    objectName: "saveProjectButton"
                                    text: settings.busy ? qsTr("Saving...") : qsTr("Save")
                                    variant: "primary"
                                    enabled: settings.dirty && !settings.busy
                                    implicitHeight: Look.minHit
                                    onClicked: settings.save()
                                    Accessible.name: text
                                }
                                TaosButton {
                                    objectName: "undoProjectButton"
                                    text: qsTr("Undo")
                                    enabled: settings.dirty && !settings.busy
                                    implicitHeight: Look.minHit
                                    onClicked: settings.undo()
                                    Accessible.name: text
                                }
                                Item { Layout.fillWidth: true }
                            }

                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: 1
                                color: Look.hairline
                            }

                            TaosText {
                                text: qsTr("Identifiers")
                                font.pixelSize: Look.title
                                font.weight: Font.DemiBold
                                color: Look.text
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: Look.space2
                                TaosText {
                                    text: qsTr("Short name")
                                    color: Look.textSecondary
                                    font.pixelSize: Look.small
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Look.space2
                                    TaosField {
                                        id: slugField
                                        objectName: "projectSlugField"
                                        Layout.fillWidth: true
                                        implicitHeight: Look.minHit
                                        text: settings.slug
                                        readOnly: true
                                        Accessible.role: Accessible.StaticText
                                        Accessible.name: qsTr("Short name")
                                        Accessible.description: qsTr("Read only")
                                    }
                                    TaosButton {
                                        objectName: "copySlugButton"
                                        text: root.copied === "slug" ? qsTr("Copied") : qsTr("Copy")
                                        implicitHeight: Look.minHit
                                        onClicked: root.copyValue(settings.slug, "slug", qsTr("Short name copied"))
                                        Accessible.name: qsTr("Copy short name")
                                    }
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: Look.space2
                                TaosText {
                                    text: qsTr("Project ID")
                                    color: Look.textSecondary
                                    font.pixelSize: Look.small
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Look.space2
                                    TaosField {
                                        id: idField
                                        objectName: "projectIdField"
                                        Layout.fillWidth: true
                                        implicitHeight: Look.minHit
                                        text: settings.projectCode
                                        readOnly: true
                                        Accessible.role: Accessible.StaticText
                                        Accessible.name: qsTr("Project ID")
                                        Accessible.description: qsTr("Read only")
                                    }
                                    TaosButton {
                                        objectName: "copyProjectIdButton"
                                        text: root.copied === "id" ? qsTr("Copied") : qsTr("Copy")
                                        implicitHeight: Look.minHit
                                        onClicked: root.copyValue(settings.projectCode, "id", qsTr("Project ID copied"))
                                        Accessible.name: qsTr("Copy project ID")
                                    }
                                }
                            }
                        }
                    }

                    StatusBanner {
                        objectName: "settingsActionError"
                        Layout.fillWidth: true
                        visible: settings.actionError !== ""
                        text: settings.actionError
                        tone: "danger"
                        glyph: "alert"
                        actionText: qsTr("Dismiss")
                        onAction: settings.clearActionError()
                    }

                    DangerZone {
                        Layout.fillWidth: true
                        narrow: root.narrow
                        engine: settings
                        projectId: settings.projectId
                        projectName: settings.savedName
                        busy: settings.busy
                    }

                    ArchivedProjects {
                        Layout.fillWidth: true
                        narrow: root.narrow
                        engine: settings
                    }
                }
            }
        }
    }

    TextEdit {
        id: copyHelper
        visible: false
        objectName: "settingsCopyHelper"
    }
}
