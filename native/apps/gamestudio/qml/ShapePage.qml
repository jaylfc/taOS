// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Game 1.0

// Shape: the game as it is now (the preview) beside what is in its scene. This first build shows and explains;
// changes are asked of the agent and arrive as proposals. The preview comes from whichever source the engine
// offers: frames from the game engine when it is installed, otherwise a still picture of the level.
Page {
    id: page
    property bool active: false
    signal goHome()
    signal askAgent()
    readonly property bool has: GameStudio.currentId !== ""
    readonly property var project: GameStudio.current
    readonly property bool twoPane: !narrow && columnWidth >= 980
    // the preview starts when the room is shown, not before: nothing runs for a room nobody is looking at
    onActiveChanged: if (active && has && GameStudio.preview.stateName === "idle") GameStudio.startPreview()
    function kindName(kind, n) {
        switch (kind) {
        case "player": return qsTr("Player")
        case "ground": return n === 1 ? qsTr("Ground piece") : qsTr("Ground pieces")
        case "block": return n === 1 ? qsTr("Block") : qsTr("Blocks")
        case "track": return n === 1 ? qsTr("Track piece") : qsTr("Track pieces")
        case "pickup": return n === 1 ? qsTr("Pickup") : qsTr("Pickups")
        case "hazard": return n === 1 ? qsTr("Hazard") : qsTr("Hazards")
        default: return n === 1 ? qsTr("Goal") : qsTr("Goals")
        }
    }

    // ---- no project open
    ColumnLayout {
        objectName: "shapeEmpty"
        visible: !page.has
        Layout.fillWidth: true
        Layout.maximumWidth: page.columnWidth
        Layout.topMargin: Look.space6 * 2
        spacing: Look.space4
        EmptyState { Layout.alignment: Qt.AlignHCenter; glyph: "layers"; title: qsTr("No game open")
                     detail: qsTr("Open a game in Home, or create one, and it shows here with its preview and its scene.") }
        TaosButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Go to Home"); onClicked: page.goHome() }
    }

    RowLayout {
        visible: page.has
        Layout.fillWidth: true
        spacing: Look.space3
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            TaosText { objectName: "shapeTitle"; text: page.project.title || ""; Layout.fillWidth: true; elide: Text.ElideRight
                       font.pixelSize: Look.pageTitle; font.weight: Font.DemiBold
                       Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
            TaosText { text: (page.project.templateTitle || "") + " · " + (page.project.dimension || ""); color: Look.textSecondary
                       Layout.fillWidth: true; elide: Text.ElideRight }
        }
        TaosButton { objectName: "shapeAsk"; glyph: "sparkles"; text: page.narrow ? qsTr("Ask") : qsTr("Ask the agent"); onClicked: page.askAgent() }
    }

    GridLayout {
        visible: page.has
        Layout.fillWidth: true
        columns: page.twoPane ? 2 : 1
        columnSpacing: Look.space5
        rowSpacing: Look.space5

        PreviewPane {
            id: pane
            objectName: "shapePreview"
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            Layout.preferredHeight: Math.min(heightFor(width), Math.max(260, page.height - 150))
            centered: false
            source: GameStudio.preview
            placeholder: page.project.cover || ""
            note: GameStudio.previewNote
            onStartRequested: GameStudio.startPreview()
            onPauseRequested: GameStudio.preview.pause()
            onResumeRequested: GameStudio.preview.resume()
            onStopRequested: GameStudio.stopPreview()
        }

        ColumnLayout {
            Layout.alignment: Qt.AlignTop
            Layout.fillWidth: !page.twoPane
            Layout.preferredWidth: page.twoPane ? 320 : -1
            Layout.maximumWidth: page.twoPane ? 320 : page.columnWidth
            spacing: Look.space4
            GlassPanel {
                objectName: "shapeScene"
                Layout.fillWidth: true
                implicitHeight: scene.implicitHeight + Look.space4 * 2
                ColumnLayout {
                    id: scene
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space4 }
                    spacing: Look.space2
                    TaosText { text: qsTr("In the scene"); font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold }
                    Repeater {
                        model: page.project.outline || []
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            TaosText { text: page.kindName(modelData.kind, modelData.count); Layout.fillWidth: true; color: Look.textSecondary }
                            TaosText { text: modelData.count; font.features: { "tnum": 1 }; font.weight: Font.Medium }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.topMargin: Look.space1; Layout.bottomMargin: Look.space1; height: 1; color: Look.hairline }
                    RowLayout {
                        Layout.fillWidth: true
                        TaosText { text: qsTr("Level size"); Layout.fillWidth: true; color: Look.textSecondary }
                        TaosText { text: qsTr("%1 cells").arg(page.project.levelSize || ""); font.features: { "tnum": 1 }; font.weight: Font.Medium }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        TaosText { text: qsTr("Seen from"); Layout.fillWidth: true; color: Look.textSecondary }
                        TaosText { text: page.project.view === "top" ? qsTr("Above") : qsTr("The side"); font.weight: Font.Medium }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        TaosText { text: qsTr("Engine"); Layout.fillWidth: true; color: Look.textSecondary }
                        TaosText { text: qsTr("Godot 4"); font.weight: Font.Medium }
                    }
                }
            }
            TaosText {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                lineHeight: 1.35
                color: Look.textSecondary
                text: qsTr("Tools for moving and tuning things by hand are not built yet. Ask the agent for a change: it comes back as a proposal with before and after pictures, and nothing changes until you accept.")
            }
        }
    }
}
