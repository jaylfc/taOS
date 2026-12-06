// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Game 1.0

// The panel beside the asset grid. `mode`: detail (one asset and its record), import (a file from this computer,
// with the licence the person states), create (a new asset made with Blender, asked of the agent or made here).
// Blender is a separate program: when it is not installed the panel says so and what to do, and still looks done.
Item {
    id: root
    property bool narrow: false
    property string mode: ""
    property var asset: ({})
    signal close()
    signal imported()
    signal askedAgent()

    readonly property var tools: GameStudio.tools
    readonly property bool hasBlender: !!tools.blender && tools.blender.found
    readonly property var bridge: tools["blender-mcp"] || ({})
    property int shot: 0
    property string actionError: ""
    onAssetChanged: { shot = 0; actionError = "" }
    onModeChanged: actionError = ""

    component Fact: RowLayout {
        property string label: ""
        property string value: ""
        property bool mono: false
        visible: value !== ""
        Layout.fillWidth: true
        spacing: Look.space3
        TaosText { text: parent.label; Layout.preferredWidth: 96; Layout.alignment: Qt.AlignTop; color: Look.textSecondary }
        TaosText { text: parent.value; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3
                   font.family: parent.mono ? Look.monoFamily : Look.family
                   Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: parent.label + ": " + parent.value }
    }
    // Blender is not here: a finished state, not a dead end
    component InstallBlender: GlassPanel {
        Layout.fillWidth: true
        implicitHeight: ib.implicitHeight + Look.space4 * 2
        ColumnLayout {
            id: ib
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space4 }
            spacing: Look.space3
            RowLayout {
                spacing: Look.space3
                Rectangle { width: 40; height: 40; radius: Look.radiusControl + 2; color: Look.field; border.width: 1; border.color: Look.hairline
                            Glyph { anchors.centerIn: parent; name: "box"; size: 20; stroke: 1.6; color: Look.textSecondary } }
                TaosText { text: qsTr("Blender is not on this computer"); Layout.fillWidth: true; wrapMode: Text.Wrap
                           font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold }
            }
            TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary
                       text: qsTr("3D assets are made and opened with Blender, a free program that is installed on its own. Everything else in Game Studio works without it.") }
            TaosButton { objectName: "installBlender"; glyph: "download"; text: qsTr("Get Blender in the Store"); enabled: false }
            TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textTertiary
                       text: qsTr("Blender does not have a Store page yet. Until it does, install it from your system's software source and reopen this panel.") }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: root.narrow ? Look.space2 : Look.space4; Layout.rightMargin: Look.space3
            Layout.topMargin: Look.space3; Layout.bottomMargin: Look.space3
            spacing: Look.space2
            TaosButton { visible: root.narrow; variant: "ghost"; glyph: "chevron-left"; text: qsTr("Assets"); onClicked: root.close() }
            TaosText { objectName: "panelTitle"; Layout.fillWidth: true; elide: Text.ElideRight; font.pixelSize: Look.title; font.weight: Font.DemiBold
                       horizontalAlignment: root.narrow ? Text.AlignRight : Text.AlignLeft
                       text: root.mode === "import" ? qsTr("Import a file") : root.mode === "create" ? qsTr("Create with agent") : (root.asset.name || "")
                       Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
            TaosButton { visible: !root.narrow; objectName: "panelClose"; compact: true; variant: "ghost"; glyph: "x"; accessibleName: qsTr("Close the panel"); onClicked: root.close() }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

        Flickable {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: width
            contentHeight: body.implicitHeight + Look.space4 * 2
            boundsBehavior: Flickable.StopAtBounds
            C.ScrollBar.vertical: C.ScrollBar { policy: C.ScrollBar.AsNeeded
                contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar } }
            ColumnLayout {
                id: body
                x: Look.space4; y: Look.space4
                width: Math.min(parent.width - Look.space4 * 2, 640)
                spacing: Look.space4

                // ================= one asset =================
                ColumnLayout {
                    objectName: "assetDetail"
                    visible: root.mode === "detail"
                    Layout.fillWidth: true
                    spacing: Look.space4
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.maximumWidth: 420
                        Layout.alignment: Qt.AlignHCenter
                        // the pictures around a model are square; an image keeps a 4:3 box and is fitted inside it
                        implicitHeight: Math.round(width * ((root.asset.pictureUrls || []).length > 0 ? 1 : 3 / 4))
                        radius: Look.radiusCard
                        color: Look.field
                        border.width: 1; border.color: Look.hairline
                        clip: true
                        readonly property var pics: root.asset.pictureUrls || []
                        readonly property string showing: pics.length > 0 ? pics[Math.min(root.shot, pics.length - 1)] : (root.asset.thumb || "")
                        Image { anchors { fill: parent; margins: 1 } visible: parent.showing !== ""; source: parent.showing
                                fillMode: Image.PreserveAspectFit; asynchronous: true; sourceSize.width: 1000 }
                        Glyph { anchors.centerIn: parent; visible: parent.showing === ""
                                name: root.asset.kind === "model" ? "box" : root.asset.kind === "audio" ? "music" : root.asset.kind === "image" ? "image" : "file"
                                size: 44; stroke: 1.4; color: Look.textTertiary }
                    }
                    RowLayout {
                        visible: (root.asset.pictureUrls || []).length > 1
                        Layout.fillWidth: true
                        spacing: Look.space2
                        TaosButton { compact: true; variant: "ghost"; glyph: "chevron-left"; accessibleName: qsTr("Turn left")
                                     onClicked: root.shot = (root.shot + root.asset.pictureUrls.length - 1) % root.asset.pictureUrls.length }
                        TaosText { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Look.small; color: Look.textSecondary
                                   font.features: { "tnum": 1 }
                                   text: qsTr("View %1 of %2").arg(root.shot + 1).arg((root.asset.pictureUrls || []).length) }
                        TaosButton { compact: true; variant: "ghost"; glyph: "chevron-right"; accessibleName: qsTr("Turn right")
                                     onClicked: root.shot = (root.shot + 1) % root.asset.pictureUrls.length }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space2
                        RowLayout {
                            spacing: Look.space2
                            LicenceChip { objectName: "detailLicence"; label: root.asset.licenceLabel || ""; licenceClass: root.asset.licenceClass || "unknown" }
                            Chip { text: root.asset.kindLabel || "" }
                        }
                        TaosText { text: root.asset.licenceMeaning || ""; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary }
                    }
                    GlassPanel {
                        Layout.fillWidth: true
                        implicitHeight: facts.implicitHeight + Look.space4 * 2
                        ColumnLayout {
                            id: facts
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space4 }
                            spacing: Look.space2
                            TaosText { text: qsTr("Where it came from"); font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold; Layout.bottomMargin: Look.space1 }
                            Fact { label: qsTr("Source"); value: root.asset.sourceLabel || "" }
                            Fact { label: qsTr("Made by"); value: root.asset.author || "" }
                            Fact { label: qsTr("Credit"); value: root.asset.credit || "" }
                            Fact { label: qsTr("Tool"); value: root.asset.recipe && root.asset.recipe.tool ? root.asset.recipe.tool + (root.asset.recipe.toolVersion ? " " + root.asset.recipe.toolVersion : "") : "" }
                            Fact { label: qsTr("Asked for"); value: root.asset.recipe && root.asset.recipe.prompt ? root.asset.recipe.prompt : "" }
                            Fact { label: qsTr("Added"); value: root.asset.addedText || "" }
                            Fact { label: qsTr("Size"); value: root.asset.sizeText || "" }
                            Fact { label: qsTr("File"); value: root.asset.id || ""; mono: true }
                            TaosText { visible: root.asset.recorded === false; Layout.fillWidth: true; Layout.topMargin: Look.space1; wrapMode: Text.Wrap
                                       lineHeight: 1.3; font.pixelSize: Look.small; color: Look.textTertiary
                                       text: qsTr("This file was put in the folder by hand, so nothing is recorded about it.") }
                        }
                    }
                    ColumnLayout {
                        visible: root.asset.kind === "model"
                        Layout.fillWidth: true
                        spacing: Look.space3
                        TaosButton { objectName: "openInBlender"; visible: root.hasBlender; glyph: "external"; text: qsTr("Open in Blender")
                                     onClicked: root.actionError = GameStudio.openInBlender(root.asset.id) }
                        InstallBlender { visible: !root.hasBlender; objectName: "detailInstallBlender" }
                    }
                }

                // ================= import =================
                ColumnLayout {
                    id: importForm
                    objectName: "assetImport"
                    visible: root.mode === "import"
                    Layout.fillWidth: true
                    spacing: Look.space4
                    property url file: ""
                    property string licence: "unknown"
                    property string source: "imported"
                    readonly property string licenceClass: {
                        for (const l of GameStudio.licences) if (l.id === licence) return l["class"]
                        return "unknown"
                    }
                    function meaning(cls) {
                        return cls === "free" ? qsTr("You can use this anywhere, including in games you share.")
                             : cls === "share-alike" ? qsTr("You can use this. A game you share with it must carry the same terms for its art.")
                             : cls === "non-commercial" ? qsTr("You can use this in free games only.")
                             : qsTr("Fine for your own use. Before you share the game, say what its licence is.")
                    }
                    TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary
                               text: qsTr("The file is copied into the game. The one you pick stays where it is.") }
                    // drop a file here, or choose one
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 112
                        radius: Look.radiusCard
                        color: drop.containsDrag ? Look.selection : Look.field
                        border.width: drop.containsDrag ? 2 : 1
                        border.color: drop.containsDrag ? Look.accent : Look.hairline
                        DropArea { id: drop; anchors.fill: parent; onDropped: (d) => { if (d.hasUrls && d.urls.length > 0) importForm.file = d.urls[0] } }
                        ColumnLayout {
                            anchors.centerIn: parent
                            width: parent.width - Look.space5 * 2
                            spacing: Look.space2
                            TaosText { objectName: "importFileName"; Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideMiddle
                                       font.weight: String(importForm.file) !== "" ? Font.DemiBold : Font.Normal
                                       color: String(importForm.file) !== "" ? Look.text : Look.textSecondary
                                       text: String(importForm.file) !== "" ? String(importForm.file).split("/").pop() : qsTr("Drop an image, a model or a sound here") }
                            TaosButton { Layout.alignment: Qt.AlignHCenter; objectName: "importChoose"; glyph: "folder"
                                         text: String(importForm.file) !== "" ? qsTr("Choose another") : qsTr("Choose a file")
                                         onClicked: { picker.active = true; if (picker.item) picker.item.open() } }
                        }
                    }
                    Loader {
                        id: picker
                        active: false
                        source: "ImportDialog.qml"
                        onLoaded: item.open()
                        Connections { target: picker.item; ignoreUnknownSignals: true
                                      function onPicked(file) { importForm.file = file } }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space2
                        TaosText { text: qsTr("Licence"); font.weight: Font.DemiBold }
                        TaosCombo {
                            objectName: "importLicence"
                            Layout.fillWidth: true
                            accessibleName: qsTr("Licence of the file")
                            textRole: "label"; valueRole: "id"
                            model: GameStudio.licences
                            Component.onCompleted: currentIndex = Math.max(0, indexOfValue(importForm.licence))
                            onActivated: importForm.licence = currentValue
                        }
                        TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3; font.pixelSize: Look.small
                                   color: importForm.licenceClass === "unknown" ? Look.warning : Look.textSecondary
                                   text: importForm.meaning(importForm.licenceClass) }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space2
                        TaosText { text: qsTr("Who made it"); font.weight: Font.DemiBold }
                        TaosField { id: author; objectName: "importAuthor"; Layout.fillWidth: true; placeholderText: qsTr("A name, for the credits") }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space2
                        TaosText { text: qsTr("Where it is from"); font.weight: Font.DemiBold }
                        Segmented {
                            Layout.fillWidth: true
                            accessibleName: qsTr("Where the file is from")
                            model: [{id: "imported", text: qsTr("Elsewhere")}, {id: "made-here", text: qsTr("I made it")}, {id: "pack", text: qsTr("A pack")}]
                            currentId: importForm.source
                            onActivated: (id) => { importForm.source = id; if (id === "made-here" && importForm.licence === "unknown") importForm.licence = "own" }
                        }
                    }
                    TaosButton {
                        objectName: "importAdd"
                        variant: "primary"; glyph: "plus"; text: qsTr("Add to the game")
                        enabled: String(importForm.file) !== ""
                        onClicked: {
                            root.actionError = GameStudio.importAsset(importForm.file, importForm.licence, author.text, importForm.source)
                            if (root.actionError === "") { importForm.file = ""; author.text = ""; root.imported() }
                        }
                    }
                }

                // ================= create =================
                ColumnLayout {
                    objectName: "assetCreate"
                    visible: root.mode === "create"
                    Layout.fillWidth: true
                    spacing: Look.space4
                    InstallBlender { visible: !root.hasBlender; objectName: "createInstallBlender" }
                    ColumnLayout {
                        visible: root.hasBlender
                        Layout.fillWidth: true
                        spacing: Look.space4
                        TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary
                                   text: qsTr("Say what you need. It is made with Blender and comes back as a proposal with pictures all the way round. It joins the game only when you accept.") }
                        TaosArea { id: want; objectName: "createPrompt"; Layout.fillWidth: true; rows: 3; maximumLength: 600
                                   placeholderText: qsTr("For example: an old oil barrel for the harbour level"); accessibleName: qsTr("What to make") }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: Look.space2
                            TaosText { text: qsTr("Name"); font.weight: Font.DemiBold }
                            TaosField { id: assetName; objectName: "createAssetName"; Layout.fillWidth: true; placeholderText: qsTr("Oil barrel"); maximumLength: 40 }
                        }
                        RowLayout {
                            visible: GameStudio.assetJob !== "working"
                            Layout.fillWidth: true
                            spacing: Look.space2
                            TaosButton {
                                objectName: "createAsk"
                                variant: "primary"; glyph: "sparkles"
                                text: GameStudio.chat.state === "ready" && GameStudio.chat.agentName !== "" ? qsTr("Ask %1").arg(GameStudio.chat.agentName) : qsTr("Ask the agent")
                                enabled: GameStudio.chat.state === "ready" && want.text.trim() !== ""
                                onClicked: if (GameStudio.askAgentForAsset(assetName.text, want.text)) { want.text = ""; assetName.text = ""; root.askedAgent() }
                            }
                            TaosButton {
                                objectName: "createHere"
                                glyph: "box"; text: qsTr("Make it here")
                                enabled: want.text.trim() !== "" || assetName.text.trim() !== ""
                                onClicked: GameStudio.makeAsset(assetName.text, want.text)
                            }
                        }
                        TaosText { visible: GameStudio.chat.state !== "ready" && GameStudio.assetJob !== "working"; Layout.fillWidth: true; wrapMode: Text.Wrap
                                   font.pixelSize: Look.small; color: Look.textTertiary; lineHeight: 1.3
                                   text: qsTr("No agent is in this game's conversation right now. Make it here runs Blender on this computer with a few built-in shapes.") }
                        ColumnLayout {
                            objectName: "createWorking"
                            visible: GameStudio.assetJob === "working"
                            Layout.fillWidth: true
                            spacing: Look.space2
                            TaosText { text: qsTr("Blender is making it"); font.weight: Font.DemiBold }
                            ProgressTrack { Layout.fillWidth: true; indeterminate: true }
                            TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textSecondary
                                       text: qsTr("The model, its pictures and its smaller versions arrive under Waiting for you.") }
                        }
                        RowLayout {
                            objectName: "createFailed"
                            visible: GameStudio.assetJob === "failed"
                            Layout.fillWidth: true
                            spacing: Look.space2
                            Glyph { name: "alert"; size: 14; stroke: 2; color: Look.danger; Layout.alignment: Qt.AlignTop }
                            TaosText { text: qsTr("It could not be made. %1").arg(GameStudio.assetJobError); Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.danger; lineHeight: 1.3
                                       Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text }
                        }

                        // letting an agent drive Blender itself
                        GlassPanel {
                            objectName: "bridgeCard"
                            Layout.fillWidth: true
                            implicitHeight: br.implicitHeight + Look.space4 * 2
                            ColumnLayout {
                                id: br
                                anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space4 }
                                spacing: Look.space3
                                RowLayout {
                                    Layout.fillWidth: true
                                    TaosText { text: qsTr("Let an agent drive Blender"); Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold }
                                    Chip { objectName: "bridgeState"
                                           text: !root.bridge.found ? qsTr("Not installed") : GameStudio.bridgeRunning ? qsTr("Running") : root.bridge.accepted ? qsTr("Ready") : qsTr("Needs your OK")
                                           tone: GameStudio.bridgeRunning ? "success" : "neutral" }
                                }
                                TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; color: Look.textSecondary
                                           text: !root.bridge.found
                                                 ? qsTr("A community bridge lets an agent work inside Blender step by step. It is a separate program that does not come with taOS. When it is installed, it shows up here.")
                                                 : !root.bridge.accepted
                                                 ? qsTr("The Blender bridge is a separate community program under the GPL-3.0 licence. taOS starts it only if you accept that licence. It runs as its own process and is never part of taOS.")
                                                 : qsTr("The bridge runs as its own process while you want it, and stops when you close Game Studio.") }
                                TaosButton { objectName: "bridgeAccept"; visible: !!root.bridge.found && !root.bridge.accepted; text: qsTr("Accept the GPL-3.0 licence")
                                             onClicked: root.actionError = GameStudio.acceptBridgeLicence() }
                                TaosButton { objectName: "bridgeStart"; visible: !!root.bridge.found && !!root.bridge.accepted && !GameStudio.bridgeRunning; glyph: "play"; text: qsTr("Start the bridge")
                                             onClicked: root.actionError = GameStudio.startBridge() }
                                TaosButton { objectName: "bridgeStop"; visible: GameStudio.bridgeRunning; glyph: "square"; text: qsTr("Stop the bridge")
                                             onClicked: GameStudio.stopBridge() }
                            }
                        }
                    }
                }

                // an error from any action in the panel
                RowLayout {
                    visible: root.actionError !== ""
                    Layout.fillWidth: true
                    spacing: Look.space2
                    Glyph { name: "alert"; size: 14; stroke: 2; color: Look.danger; Layout.alignment: Qt.AlignTop }
                    TaosText { objectName: "panelError"; text: root.actionError; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.danger; lineHeight: 1.3
                               Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text }
                }
            }
        }
    }
}
