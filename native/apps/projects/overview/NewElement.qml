// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

Dialog {
    objectName: "newElementDialog"
    visible: false
    modal: true
    title: qsTr("New element")

    // The refusal line shown when the controller rejects the creation
    TaosText {
        objectName: "refusalText"
        visible: false
        color: Look.danger
        font.pixelSize: Look.small
        topMargin: Look.space2
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Look.space4
        spacing: Look.space3

        TaosText {
            text: qsTr("Name")
            color: Look.textSecondary
            font.pixelSize: Look.small
        }
        TaosTextField {
            objectName: "elementName"
            placeholderText: qsTr("Element name")
            text: ""
            Layout.fillWidth: true
        }

        TaosText {
            text: qsTr("Short name (slug)")
            color: Look.textSecondary
            font.pixelSize: Look.small
        }
        TaosTextField {
            objectName: "elementSlug"
            placeholderText: qsTr("element-slug")
            text: ""
            pattern: "[a-z0-9-]+"
            Layout.fillWidth: true
        }

        TaosText {
            text: qsTr("Type")
            color: Look.textSecondary
            font.pixelSize: Look.small
        }
        C.ComboBox {
            objectName: "elementType"
            implicitWidth: 150
            implicitHeight: -1
            editable: false
            QAbstractItemModel {}
            model: [
                "generic",
                "code",
                "website",
                "design",
                "docs",
                "marketing",
                "business"
            ]
            textRole: ""
            onActivated: {
                // Update the label display
                const types = {
                    "generic": "Element",
                    "code": "Code repo",
                    "website": "Website",
                    "design": "Design collection",
                    "docs": "Docs",
                    "marketing": "Marketing",
                    "business": "Business planning"
                }
                // The label is shown in the card after creation
            }
        }

        TaosText {
            text: qsTr("Owner (optional)")
            color: Look.textSecondary
            font.pixelSize: Look.small
        }
        C.ComboBox {
            objectName: "elementOwner"
            implicitWidth: 150
            implicitHeight: -1
            editable: false
            model: []
            textRole: ""
        }

        TaosText {
            text: qsTr("Description")
            color: Look.textSecondary
            font.pixelSize: Look.small
        }
        TaosTextArea {
            objectName: "elementDescription"
            placeholderText: qsTr("Description (optional)")
            rows: 3
            Layout.fillWidth: true
        }

        TaosButton {
            objectName: "cancelButton"
            text: qsTr("Cancel")
            Layout.minimumHeight: root.narrow ? 44 : 0
            onClicked: dialog.reject()
        }

        TaosButton {
            objectName: "createButton"
            text: qsTr("Create")
            Layout.minimumHeight: root.narrow ? 44 : 0
            enabled: elementName.text.trimmed.length > 0
            onClicked: {
                // Validate and create
                const name = elementName.text.trimmed
                const slug = elementSlug.text.trimmed || name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "")
                const type = elementType.currentText?.toLowerCase() || "generic"
                const owner = elementOwner.currentText
                const description = elementDescription.text.trimmed

                if (!name) {
                    dialog.reject()
                    return
                }

                // Send create request to the controller
                // The engine will handle the API call
                engine.createElement(
                    context.project.id,
                    name,
                    slug,
                    type,
                    description,
                    owner || null
                )
                dialog.accept()
            }
        }
    }
}