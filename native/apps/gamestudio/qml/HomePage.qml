// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Game 1.0

// Home: carry on with the last game, the other projects, and the templates to start a new one from.
Page {
    id: page
    signal openProject(string id)
    signal openAssets(string id)
    signal newGame(string templateId)

    readonly property var projects: GameStudio.projects
    readonly property bool loading: !GameStudio.loaded
    readonly property var latest: {
        for (const p of projects) if (!p.unreadable) return p
        return null
    }
    readonly property var others: projects.filter(p => !page.latest || p.id !== page.latest.id)
    // room for the last game and the others side by side (an ultrawide window)
    readonly property bool sideBySide: columnWidth >= 1800 && !!latest && others.length > 0
    function metaOf(p) {
        const bits = []
        if (p.templateTitle) bits.push(p.templateTitle)
        if (p.openedText) bits.push(qsTr("opened %1").arg(p.openedText.toLowerCase()))
        return bits.join(" · ")
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space3
        TaosText { text: qsTr("Your games"); Layout.fillWidth: true; font.pixelSize: Look.pageTitle; font.weight: Font.DemiBold
                   Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
        TaosButton { objectName: "newGame"; variant: "primary"; glyph: "plus"; text: qsTr("New game"); onClicked: page.newGame("") }
    }

    // ---- loading: the shape of what is coming
    ColumnLayout {
        objectName: "homeLoading"
        visible: page.loading
        Layout.fillWidth: true
        spacing: Look.space5
        Skeleton { Layout.fillWidth: true; Layout.preferredHeight: page.narrow ? 300 : 240; radius: Look.radiusCard }
        Skeleton { Layout.preferredWidth: 180; Layout.preferredHeight: 22 }
        Flow {
            Layout.fillWidth: true
            spacing: page.gap
            Repeater { model: page.narrow ? 2 : 4
                Skeleton { width: page.cellWidth(280); height: Math.round(width * 9 / 16) + 64; radius: Look.radiusCard } }
        }
    }

    // ---- nothing yet: say how to start
    GlassPanel {
        objectName: "homeEmpty"
        visible: !page.loading && page.projects.length === 0
        Layout.fillWidth: true
        implicitHeight: emptyCol.implicitHeight + Look.space6 * 2
        ColumnLayout {
            id: emptyCol
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: page.narrow ? Look.space4 : Look.space6 }
            spacing: Look.space3
            TaosText { text: qsTr("Make your first game"); font.pixelSize: Look.heading; font.weight: Font.DemiBold
                       Layout.fillWidth: true; wrapMode: Text.Wrap }
            TaosText { Layout.fillWidth: true; Layout.maximumWidth: 640; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary; font.pixelSize: Look.bodyMedium
                       text: qsTr("Describe an idea in a sentence or pick a template below. The game is an ordinary project in a folder of yours, and an agent can build beside you: it proposes, you approve.") }
            TaosButton { Layout.topMargin: Look.space2; variant: "primary"; glyph: "wand"; text: qsTr("Describe a game"); onClicked: page.newGame("") }
        }
    }

    GridLayout {
    visible: !page.loading && page.projects.length > 0
    Layout.fillWidth: true
    columns: page.sideBySide ? 2 : 1
    columnSpacing: Look.space5
    rowSpacing: Look.space5

    // ---- carry on with the last one
    GlassPanel {
        id: resume
        objectName: "homeContinue"
        visible: !page.loading && !!page.latest
        // sharing the row it keeps a fixed, comfortable width; alone it takes the row
        Layout.fillWidth: !page.sideBySide
        Layout.preferredWidth: page.sideBySide ? 1040 : -1
        Layout.maximumWidth: page.sideBySide ? 1040 : page.columnWidth
        Layout.alignment: Qt.AlignTop
        readonly property bool stacked: page.narrow || page.columnWidth < 720
        readonly property real coverWidth: stacked ? width - 2 : Math.min(480, Math.round(width * 0.42))
        implicitHeight: stacked ? resumeCover.height + resumeText.implicitHeight + Look.space4 * 2 : Math.max(resumeCover.height + 2, resumeText.implicitHeight + Look.space5 * 2)
        CoverArt {
            id: resumeCover
            x: 1; y: 1
            width: resume.coverWidth
            height: Math.round(width * 9 / 16)
            radius: Look.radiusCard - 1
            roundBottom: !resume.stacked
            source: page.latest ? page.latest.cover : ""
            name: page.latest ? page.latest.title : ""
            backdrop: Look.ground
        }
        ColumnLayout {
            id: resumeText
            anchors {
                left: resume.stacked ? parent.left : resumeCover.right; right: parent.right
                top: resume.stacked ? resumeCover.bottom : undefined
                verticalCenter: resume.stacked ? undefined : parent.verticalCenter
                leftMargin: resume.stacked ? Look.space4 : Look.space5; rightMargin: resume.stacked ? Look.space4 : Look.space5
                topMargin: Look.space4
            }
            spacing: Look.space2
            TaosText { text: page.latest ? page.latest.title : ""; Layout.fillWidth: true; elide: Text.ElideRight
                       font.pixelSize: Look.heading; font.weight: Font.DemiBold }
            TaosText { text: page.latest ? page.metaOf(page.latest) : ""; Layout.fillWidth: true; elide: Text.ElideRight; color: Look.textSecondary }
            TaosText { visible: text !== ""; text: page.latest && page.latest.prompt ? page.latest.prompt : ""; Layout.fillWidth: true; Layout.maximumWidth: 640
                       wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight; lineHeight: 1.3; color: Look.textSecondary }
            RowLayout {
                Layout.topMargin: Look.space2
                spacing: Look.space2
                TaosButton { objectName: "continueGame"; variant: "primary"; glyph: "play"; text: qsTr("Continue"); onClicked: page.openProject(page.latest.id) }
                TaosButton { glyph: "box"; text: qsTr("Assets"); onClicked: page.openAssets(page.latest.id) }
            }
        }
    }

    // ---- the other projects
    ColumnLayout {
        id: recent
        visible: !page.loading && page.others.length > 0
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignTop
        spacing: Look.space3
        SectionHeader { Layout.fillWidth: true; title: qsTr("Recent"); showAction: false }
        Flow {
            id: recentFlow
            objectName: "homeProjects"
            Layout.fillWidth: true
            spacing: page.gap
            Repeater {
                model: page.others
                delegate: CoverCard {
                    required property var modelData
                    objectName: "project-" + modelData.id
                    width: page.cellWidth(280, recentFlow.width)
                    cover: modelData.cover || ""
                    title: modelData.title
                    meta: modelData.unreadable ? "" : page.metaOf(modelData)
                    problem: modelData.unreadable ? qsTr("This project could not be read: %1. Its files are untouched.").arg(modelData.error) : ""
                    onClicked: page.openProject(modelData.id)
                }
            }
        }
    }
    }

    // ---- templates
    ColumnLayout {
        visible: !page.loading
        Layout.fillWidth: true
        spacing: Look.space3
        SectionHeader { Layout.fillWidth: true; title: qsTr("Start from a template"); showAction: false }
        Flow {
            objectName: "homeTemplates"
            Layout.fillWidth: true
            spacing: page.gap
            Repeater {
                model: GameStudio.templates
                delegate: CoverCard {
                    required property var modelData
                    objectName: "template-" + modelData.id
                    width: page.cellWidth(280)
                    cover: modelData.cover
                    title: modelData.title
                    meta: modelData.genre + " · " + modelData.dimension
                    summary: modelData.summary
                    onClicked: page.newGame(modelData.id)
                }
            }
        }
    }
}
