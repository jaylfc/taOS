// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Game 1.0

// Assets: everything the open game uses, each with the licence and the record of where it came from. A grid with
// filters; beside it (over it on a phone) one panel that shows an asset, imports a file or makes a new asset.
// An asset an agent made waits at the top as a proposal until the person accepts it.
Item {
    id: root
    property bool narrow: false
    property bool xwide: false
    property string kind: "all"
    property string licenceClass: "any"
    property string query: ""
    property string selectedId: ""
    property string panel: ""              // "" | detail | import | create
    property bool active: true             // the room is the one on screen
    signal goHome()
    signal askedAgent()

    readonly property bool has: GameStudio.currentId !== ""
    readonly property var assets: GameStudio.assets
    readonly property var report: GameStudio.licenceReport
    readonly property var shown: assets.filter(a =>
        (kind === "all" || a.kind === kind)
        && (licenceClass === "any" || a.licenceClass === licenceClass)
        && (query.trim() === "" || String(a.name).toLowerCase().indexOf(query.trim().toLowerCase()) >= 0))
    readonly property bool panelOpen: has && panel !== ""
    readonly property int panelWidth: xwide ? 440 : 400
    function openAsset(id) { selectedId = id; panel = "detail" }
    function closePanel() { panel = ""; selectedId = "" }
    function glyphFor(k) { return k === "image" ? "image" : k === "model" ? "box" : k === "audio" ? "music" : "file" }

    // ---- the grid and its filters
    Page {
        id: page
        narrow: root.narrow
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom; right: side.visible && !root.narrow ? side.left : parent.right }
        visible: !(root.narrow && root.panelOpen)
        readonly property int tileCols: Math.max(root.narrow ? 2 : 1, Math.floor((columnWidth + Look.space3) / (184 + Look.space3)))
        readonly property int tile: Math.floor(Math.min(260, (columnWidth - Look.space3 * (tileCols - 1)) / tileCols))

        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            TaosText { text: qsTr("Assets"); Layout.fillWidth: true; font.pixelSize: Look.pageTitle; font.weight: Font.DemiBold
                       Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
            TaosButton { objectName: "assetsImport"; visible: root.has; glyph: "plus"; text: root.narrow ? "" : qsTr("Import")
                         accessibleName: qsTr("Import a file"); onClicked: { root.selectedId = ""; root.panel = "import" } }
            TaosButton { objectName: "assetsCreate"; visible: root.has; variant: "primary"; glyph: "sparkles"; text: root.narrow ? qsTr("Create") : qsTr("Create with agent")
                         onClicked: { root.selectedId = ""; root.panel = "create" } }
        }

        // no project open
        ColumnLayout {
            objectName: "assetsNoProject"
            visible: !root.has
            Layout.fillWidth: true
            Layout.maximumWidth: page.columnWidth
            Layout.topMargin: Look.space6 * 2
            spacing: Look.space4
            EmptyState { Layout.alignment: Qt.AlignHCenter; glyph: "box"; title: qsTr("No game open")
                         detail: qsTr("Assets belong to a game. Open one in Home and its images, models and sounds show here.") }
            TaosButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Go to Home"); onClicked: root.goHome() }
        }

        // filters
        GridLayout {
            visible: root.has && root.assets.length > 0
            Layout.fillWidth: true
            columns: root.narrow ? 1 : 3
            columnSpacing: Look.space3
            rowSpacing: Look.space2
            Segmented {
                objectName: "assetsKind"
                Layout.fillWidth: root.narrow
                accessibleName: qsTr("Kind of asset")
                model: [{id: "all", text: qsTr("All")}, {id: "image", text: qsTr("Images")}, {id: "model", text: qsTr("3D")}, {id: "audio", text: qsTr("Sound")}]
                currentId: root.kind
                onActivated: (id) => root.kind = id
            }
            TaosCombo {
                objectName: "assetsLicence"
                Layout.fillWidth: root.narrow
                Layout.preferredWidth: 210
                accessibleName: qsTr("Licence")
                textRole: "text"; valueRole: "id"
                model: [{id: "any", text: qsTr("Any licence")}, {id: "free", text: qsTr("Free to use")},
                        {id: "share-alike", text: qsTr("Share-alike")}, {id: "non-commercial", text: qsTr("Free games only")},
                        {id: "unknown", text: qsTr("No licence stated")}]
                Component.onCompleted: currentIndex = Math.max(0, indexOfValue(root.licenceClass))
                onActivated: root.licenceClass = currentValue
            }
            TaosField {
                objectName: "assetsSearch"
                Layout.fillWidth: true
                Layout.maximumWidth: root.narrow ? page.columnWidth : 320
                placeholderText: qsTr("Search by name")
                onTextChanged: root.query = text
            }
        }

        // what would hold the game back when it is shared, said before it matters
        Rectangle {
            objectName: "assetsLicenceNote"
            visible: root.has && (root.report.unknown || 0) > 0
            Layout.fillWidth: true
            implicitHeight: noteRow.implicitHeight + Look.space3 * 2
            radius: Look.radiusControl + 2
            color: Look.tint(Look.warning, 0.10)
            border.width: 1; border.color: Look.tint(Look.warning, 0.30)
            RowLayout {
                id: noteRow
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: Look.space3 }
                spacing: Look.space3
                Glyph { name: "alert"; size: 16; stroke: 1.8; color: Look.warning; Layout.alignment: Qt.AlignTop }
                TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3
                           text: (root.report.unknown === 1 ? qsTr("1 asset has no licence stated.") : qsTr("%1 assets have no licence stated.").arg(root.report.unknown))
                                 + " " + qsTr("That is fine for your own use. Before you share the game, each one needs a licence you can stand behind.") }
                TaosButton { compact: true; text: qsTr("Show them"); onClicked: root.licenceClass = "unknown" }
            }
        }

        // made by an agent or by Blender, waiting for a yes or a no
        ColumnLayout {
            objectName: "assetsWaiting"
            visible: root.has && GameStudio.assetProposals.length > 0
            Layout.fillWidth: true
            spacing: Look.space3
            SectionHeader { Layout.fillWidth: true; title: qsTr("Waiting for you"); showAction: false }
            Flow {
                Layout.fillWidth: true
                spacing: page.gap
                Repeater {
                    // made only while the room is on screen: cards are not built into a page nobody is looking at
                    model: root.active ? GameStudio.assetProposals : []
                    delegate: ProposalCard {
                        id: waiting
                        required property var modelData
                        objectName: "waiting-" + modelData.id
                        width: Math.min(420, page.columnWidth)
                        proposal: modelData
                        onAccept: errorText = GameStudio.acceptProposal(modelData.id)
                        onReject: errorText = GameStudio.rejectProposal(modelData.id)
                    }
                }
            }
        }

        // nothing in the project yet
        ColumnLayout {
            objectName: "assetsEmpty"
            visible: root.has && root.assets.length === 0 && GameStudio.assetProposals.length === 0
            Layout.fillWidth: true
            Layout.maximumWidth: page.columnWidth
            Layout.topMargin: Look.space6
            spacing: Look.space4
            EmptyState { Layout.alignment: Qt.AlignHCenter; glyph: "box"; title: qsTr("No assets yet")
                         detail: qsTr("Import an image, a model or a sound, or ask the agent to make one. Each asset keeps a record of where it came from and what its licence is.") }
            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: Look.space2
                TaosButton { glyph: "plus"; text: qsTr("Import a file"); onClicked: root.panel = "import" }
                TaosButton { variant: "primary"; glyph: "sparkles"; text: qsTr("Create with agent"); onClicked: root.panel = "create" }
            }
        }
        // the filters hide everything
        ColumnLayout {
            objectName: "assetsNoMatch"
            visible: root.has && root.assets.length > 0 && root.shown.length === 0
            Layout.fillWidth: true
            Layout.maximumWidth: page.columnWidth
            Layout.topMargin: Look.space6
            spacing: Look.space4
            EmptyState { Layout.alignment: Qt.AlignHCenter; glyph: "search"; title: qsTr("Nothing matches")
                         detail: qsTr("No asset in this game fits the kind, licence and name you chose.") }
            TaosButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Clear the filters")
                         onClicked: { root.kind = "all"; root.licenceClass = "any"; root.query = "" } }
        }

        Flow {
            objectName: "assetsGrid"
            visible: root.has && root.shown.length > 0
            Layout.fillWidth: true
            spacing: Look.space3
            Repeater {
                model: root.shown
                delegate: C.AbstractButton {
                    id: tile
                    required property var modelData
                    readonly property bool on: root.selectedId === modelData.id && root.panel === "detail"
                    objectName: "asset-" + modelData.id
                    width: page.tile
                    height: Math.round(width * 3 / 4) + 62
                    hoverEnabled: true
                    focusPolicy: Qt.StrongFocus
                    Accessible.role: Accessible.Button
                    Accessible.name: modelData.name + ", " + modelData.kindLabel + ", " + modelData.licenceLabel
                    Accessible.onPressAction: clicked()
                    Keys.onReturnPressed: clicked()
                    onClicked: root.openAsset(modelData.id)
                    background: Rectangle {
                        radius: Look.radiusCard
                        color: tile.down ? Look.raised : Look.card
                        border.width: tile.visualFocus || tile.on ? 2 : 1
                        border.color: tile.visualFocus ? Look.focusRing : tile.on ? Look.accent : tile.hovered ? Look.glassStroke : Look.hairline
                    }
                    contentItem: Item {
                        Rectangle {
                            id: thumbBox
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 6 }
                            height: Math.round(tile.width * 3 / 4) - 6
                            radius: Look.radiusCard - 5
                            color: Look.field
                            clip: true
                            Image { anchors.fill: parent; visible: tile.modelData.thumb !== ""; source: tile.modelData.thumb
                                    sourceSize.width: 520; fillMode: Image.PreserveAspectCrop; asynchronous: true }
                            Glyph { anchors.centerIn: parent; visible: tile.modelData.thumb === ""; name: root.glyphFor(tile.modelData.kind)
                                    size: 30; stroke: 1.5; color: Look.textTertiary }
                        }
                        ColumnLayout {
                            anchors { left: parent.left; right: parent.right; top: thumbBox.bottom; leftMargin: Look.space3; rightMargin: Look.space3; topMargin: Look.space2 }
                            spacing: Look.space1
                            TaosText { text: tile.modelData.name; Layout.fillWidth: true; elide: Text.ElideRight; font.weight: Font.DemiBold }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Look.space2
                                LicenceChip { label: tile.modelData.licenceLabel; licenceClass: tile.modelData.licenceClass }
                                Item { Layout.fillWidth: true }
                            }
                        }
                    }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                }
            }
        }
    }

    // ---- the panel: an asset, an import, or a new asset
    Item {
        id: side
        objectName: "assetsPanel"
        visible: root.panelOpen
        width: root.narrow ? root.width : root.panelWidth
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        Rectangle { anchors.fill: parent; color: Look.ground }
        Rectangle { visible: !root.narrow; anchors { left: parent.left; top: parent.top; bottom: parent.bottom } width: 1; color: Look.hairline }
        AssetPanel {
            anchors.fill: parent
            narrow: root.narrow
            mode: root.panel
            asset: root.panel === "detail" && root.selectedId !== "" && root.assets.length >= 0 ? GameStudio.asset(root.selectedId) : ({})
            onClose: root.closePanel()
            onImported: root.closePanel()
            onAskedAgent: { root.closePanel(); root.askedAgent() }
        }
    }
}
