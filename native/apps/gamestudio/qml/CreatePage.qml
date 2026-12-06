// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Game 1.0

// Create: an idea in a sentence, a template to start from, a name. The template's level shows on the right (under
// the form on a phone). Creating makes an ordinary project, opens it in Shape with its preview, and hands the
// idea to the agent as the first message of the project's conversation.
Page {
    id: page
    signal created(string id, string prompt)
    property string templateId: "platformer"
    property alias prompt: idea.text
    property string name: ""
    property bool nameEdited: false
    readonly property var tpl: {
        for (const t of GameStudio.templates) if (t.id === templateId) return t
        return GameStudio.templates.length > 0 ? GameStudio.templates[0] : ({})
    }
    readonly property bool twoPane: !narrow && columnWidth >= 1040
    readonly property string suggested: GameStudio.titleFor(idea.text, templateId)
    function submit() {
        const title = (nameEdited && nameField.text.trim() !== "") ? nameField.text.trim() : suggested
        const id = GameStudio.createProject(title, templateId, idea.text)
        if (id === "") return
        const p = idea.text.trim()
        idea.text = ""
        nameField.text = ""
        nameEdited = false
        page.created(id, p)
    }

    GridLayout {
        Layout.fillWidth: true
        columns: page.twoPane ? 2 : 1
        columnSpacing: Look.space6
        rowSpacing: Look.space5

        // ---- the form
        ColumnLayout {
            Layout.fillWidth: true
            Layout.maximumWidth: page.twoPane ? 640 : page.columnWidth
            Layout.alignment: Qt.AlignTop
            spacing: Look.space4
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Look.space2
                TaosText { text: qsTr("Describe the game you want to make"); Layout.fillWidth: true; wrapMode: Text.Wrap
                           font.pixelSize: Look.pageTitle; font.weight: Font.DemiBold
                           Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
                TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary; font.pixelSize: Look.bodyMedium
                           text: qsTr("A sentence or two is enough. You get a working project from the template straight away, and the agent takes your idea from there, one proposal at a time.") }
            }
            TaosArea {
                id: idea
                objectName: "createIdea"
                Layout.fillWidth: true
                rows: 4
                maximumLength: 2000
                placeholderText: page.tpl.starter ? qsTr("For example: %1").arg(page.tpl.starter) : qsTr("What is the game about?")
                accessibleName: qsTr("Your idea for the game")
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Look.space2
                TaosText { text: qsTr("Start from"); font.pixelSize: Look.body; font.weight: Font.DemiBold }
                Flow {
                    id: tiles
                    objectName: "createTemplates"
                    Layout.fillWidth: true
                    spacing: Look.space2
                    readonly property int cols: width >= 560 ? 4 : 2
                    readonly property real cell: Math.floor((width - spacing * (cols - 1)) / cols)
                    Repeater {
                        model: GameStudio.templates
                        delegate: C.AbstractButton {
                            id: tile
                            required property var modelData
                            readonly property bool on: page.templateId === modelData.id
                            objectName: "pick-" + modelData.id
                            width: tiles.cell
                            height: Math.round(width * 9 / 16) + 30
                            hoverEnabled: true
                            focusPolicy: Qt.StrongFocus
                            Accessible.role: Accessible.RadioButton
                            Accessible.name: modelData.title + ", " + modelData.genre
                            Accessible.checked: on
                            Accessible.onPressAction: clicked()
                            Keys.onReturnPressed: clicked()
                            onClicked: page.templateId = modelData.id
                            background: Rectangle {
                                radius: Look.radiusControl + 2
                                color: tile.on ? Look.selection : tile.hovered ? Look.hover : "transparent"
                                border.width: tile.visualFocus || tile.on ? 2 : 1
                                border.color: tile.visualFocus ? Look.focusRing : tile.on ? Look.accent : Look.hairline
                            }
                            contentItem: Item {
                                Image {
                                    id: thumb
                                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 4 }
                                    height: Math.round(width * 9 / 16)
                                    source: tile.modelData.cover
                                    sourceSize.width: 320
                                    fillMode: Image.PreserveAspectCrop
                                    asynchronous: true
                                }
                                TaosText { anchors { left: parent.left; right: parent.right; top: thumb.bottom; bottom: parent.bottom; leftMargin: 6; rightMargin: 6 }
                                           text: tile.modelData.title; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
                                           font.pixelSize: Look.small; font.weight: tile.on ? Font.DemiBold : Font.Medium
                                           color: tile.on ? Look.text : Look.textSecondary }
                            }
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                        }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Look.space2
                TaosText { text: qsTr("Name"); font.pixelSize: Look.body; font.weight: Font.DemiBold }
                TaosField {
                    id: nameField
                    objectName: "createName"
                    Layout.fillWidth: true
                    Layout.maximumWidth: 420
                    placeholderText: page.suggested
                    accessibleName: qsTr("Name of the game")
                    maximumLength: 60
                    onTextEdited: page.nameEdited = text.trim() !== ""
                    onAccepted: page.submit()
                }
            }
            RowLayout {
                visible: GameStudio.lastError !== ""
                Layout.fillWidth: true
                spacing: Look.space2
                Glyph { name: "alert"; size: 14; stroke: 2; color: Look.danger; Layout.alignment: Qt.AlignTop }
                TaosText { objectName: "createError"; text: GameStudio.lastError; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.danger
                           Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: Look.space3
                TaosButton { objectName: "createGo"; variant: "primary"; glyph: "wand"; text: qsTr("Create game"); onClicked: page.submit() }
                TaosText {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    font.pixelSize: Look.small
                    color: Look.textTertiary
                    lineHeight: 1.3
                    text: !GameStudio.chat.signedIn ? qsTr("You are not signed in, so no agent gets the idea. You can still create and shape the game.")
                        : idea.text.trim() === "" ? qsTr("With no idea written, you start from the template as it is.")
                        : qsTr("Your idea goes to the agent as the first message of this game's conversation.")
                }
            }
        }

        // ---- what you start from
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: Look.space3
            PreviewPane {
                id: pane
                objectName: "createPreview"
                Layout.fillWidth: true
                Layout.preferredHeight: heightFor(Math.min(width, 960))
                Layout.maximumWidth: 960
                placeholder: page.tpl.cover ? page.tpl.cover : ""
                caption: qsTr("The preview starts when the game is created")
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.maximumWidth: 720
                spacing: Look.space2
                RowLayout {
                    spacing: Look.space2
                    TaosText { text: page.tpl.title || ""; font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold }
                    Chip { text: page.tpl.genre || "" }
                    Chip { text: page.tpl.dimension || "" }
                }
                TaosText { text: page.tpl.summary || ""; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary }
                TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textTertiary; font.pixelSize: Look.small
                           text: qsTr("The project is an ordinary Godot 4 project in your own folder. You can open it in any editor and take it anywhere.") }
            }
        }
    }
}
