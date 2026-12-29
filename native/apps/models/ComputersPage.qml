// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// Page 1: "On your computers"
// Shows downloaded models on this computer and cluster workers (by real computer name),
// running downloads restored from GET /api/models/downloads, local & network engines,
// and the shared model catalogue + installer (GET /api/models, POST /api/models/download).
Rectangle {
    id: root
    objectName: "computersPage"
    property var catalog
    property var providers
    readonly property bool compact: Look.isCompact(Window.width)
    property bool clusterFailed: false
    signal addEngineAsked()
    signal openEngine(string name)

    color: Look.ground

    Flickable {
        id: scroll
        objectName: "computersScroll"
        anchors.fill: parent
        contentHeight: column.implicitHeight + (root.compact ? 2 * Look.space4 : 72)
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        C.ScrollBar.vertical: TaosScrollBar {}

        ColumnLayout {
            id: column
            x: Math.round((scroll.width - width) / 2)
            y: root.compact ? Look.space4 : 28
            width: Math.min(880, scroll.width - 2 * (root.compact ? Look.space4 : Look.space5))
            spacing: 18

            // Header + actions
            Flow {
                Layout.fillWidth: true
                spacing: 8
                TaosText {
                    text: qsTr("On your computers")
                    font.pixelSize: Look.pageTitle
                    font.weight: Font.Bold
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                Item { width: 12; height: 1 }
                PillButton {
                    objectName: "addComputerBtn"
                    glyph: "cpu"
                    text: qsTr("Add a computer")
                    onClicked: root.clusterFailed = !root.catalog.openClusterApp()
                }
                PillButton {
                    objectName: "addLocalEngineBtn"
                    visible: root.providers.admin
                    glyph: "plus"
                    text: qsTr("Add engine")
                    onClicked: root.addEngineAsked()
                }
            }

            NoteCard {
                objectName: "addComputerError"
                Layout.fillWidth: true
                visible: root.clusterFailed
                tone: "danger"
                glyph: "alert"
                title: qsTr("Cluster could not be opened")
                detail: qsTr("Open Cluster from the launcher and choose Add a computer there.")
            }

            // Search + source filter
            SearchField {
                objectName: "modelsSearch"
                Layout.fillWidth: true
                placeholderText: qsTr("Search models...")
                accessibleName: qsTr("Search models")
                text: root.catalog.query
                onTextChanged: root.catalog.query = text
            }

            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: [
                        { id: "all", label: qsTr("All computers") },
                        { id: "local", label: root.catalog.controllerName },
                        { id: "workers", label: qsTr("Other computers") }
                    ]
                    delegate: PillButton {
                        required property var modelData
                        objectName: "sourceFilter_" + modelData.id
                        text: modelData.label
                        variant: root.catalog.sourceFilter === modelData.id ? "primary" : "tint"
                        onClicked: root.catalog.sourceFilter = modelData.id
                    }
                }
            }

            // Per-computer chips by real computer name when >1 worker
            Flow {
                Layout.fillWidth: true
                visible: root.catalog.sourceFilter === "workers" && root.catalog.computerNames.length > 1
                spacing: 6
                Repeater {
                    model: root.catalog.computerNames
                    delegate: PillButton {
                        required property string modelData
                        text: modelData
                        variant: root.catalog.computerFilter === modelData ? "primary" : "tint"
                        onClicked: root.catalog.computerFilter =
                            (root.catalog.computerFilter === modelData ? "" : modelData)
                    }
                }
            }

            // Partial catalogue error (main catalogue failed, worker models still shown)
            NoteCard {
                objectName: "partialCatalogBanner"
                Layout.fillWidth: true
                visible: root.catalog.partialCatalogError !== ""
                tone: "warning"
                glyph: "alert"
                title: qsTr("Could not load the main model catalogue")
                detail: root.catalog.partialCatalogError
                buttonText: qsTr("Try again")
                onPressed: root.catalog.refresh()
            }

            // Loading skeleton
            ColumnLayout {
                objectName: "computersSkeleton"
                Layout.fillWidth: true
                visible: !root.catalog.loaded && root.catalog.errorText === ""
                spacing: Look.space2
                Repeater {
                    model: 4
                    Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 54; radius: Look.radiusRow }
                }
            }

            // Full load error (no sample data!)
            ColumnLayout {
                objectName: "computersError"
                Layout.fillWidth: true
                visible: !root.catalog.loaded && root.catalog.errorText !== ""
                spacing: 12
                EmptyState {
                    Layout.fillWidth: true
                    tone: "danger"
                    glyph: "wifi-off"
                    title: qsTr("Could not load models")
                    detail: root.catalog.errorText
                }
                PillButton {
                    objectName: "computersRetry"
                    Layout.alignment: Qt.AlignHCenter
                    big: true
                    glyph: "refresh"
                    text: qsTr("Try again")
                    onClicked: root.catalog.refresh()
                }
            }

            // Running downloads
            ColumnLayout {
                objectName: "activeDownloadsSection"
                Layout.fillWidth: true
                visible: root.catalog.activeDownloads.length > 0
                spacing: 8
                SectionHeader { title: qsTr("Downloading"); showAction: false }
                CardGroup {
                    Repeater {
                        model: root.catalog.activeDownloads
                        delegate: Item {
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            implicitHeight: dlCol.implicitHeight + 20
                            ColumnLayout {
                                id: dlCol
                                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 12 }
                                spacing: 6
                                RowLayout {
                                    Layout.fillWidth: true
                                    TaosText {
                                        Layout.fillWidth: true
                                        text: modelData.name
                                        font.pixelSize: Look.body
                                        font.weight: Font.Medium
                                        elide: Text.ElideRight
                                    }
                                    TaosText {
                                        visible: modelData.status !== "error"
                                        text: modelData.percent + "%"
                                        font.pixelSize: Look.small
                                        color: Look.textSecondary
                                    }
                                    PillButton {
                                        objectName: "retryDownloadBtn_" + index
                                        visible: modelData.status === "error" && modelData.canRetry === true && root.catalog.admin
                                        text: qsTr("Retry")
                                        onClicked: root.catalog.retryDownload(modelData.modelId)
                                    }
                                    PillButton {
                                        objectName: "dismissDownloadBtn_" + index
                                        visible: modelData.status === "error"
                                        text: qsTr("Dismiss")
                                        onClicked: root.catalog.dismissDownload(modelData.modelId || modelData.downloadId)
                                    }
                                }
                                ProgressTrack {
                                    Layout.fillWidth: true
                                    visible: modelData.status !== "error"
                                    value: modelData.percent / 100.0
                                    indeterminate: modelData.status === "starting"
                                }
                                TaosText {
                                    visible: modelData.status === "error"
                                    Layout.fillWidth: true
                                    text: modelData.error || qsTr("Download failed")
                                    font.pixelSize: Look.small
                                    color: Look.danger
                                    wrapMode: Text.Wrap
                                }
                            }
                        }
                    }
                }
            }

            // Downloaded models
            ColumnLayout {
                objectName: "downloadedSection"
                Layout.fillWidth: true
                visible: root.catalog.loaded
                spacing: 8
                SectionHeader {
                    title: qsTr("Downloaded models (%1)").arg(root.catalog.downloadedModels.length)
                    showAction: false
                }
                EmptyState {
                    Layout.fillWidth: true
                    visible: root.catalog.downloadedModels.length === 0
                    glyph: "cpu"
                    title: qsTr("No downloaded models")
                    detail: root.catalog.admin
                        ? qsTr("Download a model from the catalogue below, or add a computer in Cluster.")
                        : qsTr("An administrator can download models.")
                }
                CardGroup {
                    visible: root.catalog.downloadedModels.length > 0
                    Repeater {
                        model: root.catalog.downloadedModels
                        delegate: CardRow {
                            required property var modelData
                            required property int index
                            objectName: "downloaded_" + index
                            first: index === 0
                            title: modelData.filename
                            detail: [modelData.computer, modelData.format, modelData.size]
                                .filter(function(x) { return x && x.length > 0 }).join(" · ")
                                + (modelData.deleteError ? (" · " + modelData.deleteError) : "")
                            PillButton {
                                objectName: "deleteModel_" + index
                                visible: modelData.canDelete === true
                                enabled: modelData.deleting !== true
                                glyph: "trash"
                                text: modelData.deleting ? qsTr("Removing...") : qsTr("Delete")
                                onClicked: deleteModelSheet.ask(modelData)
                            }
                        }
                    }
                }
            }

            // Local & cluster engines (from ProvidersEngine computerGroups)
            ColumnLayout {
                objectName: "computerEnginesSection"
                Layout.fillWidth: true
                visible: root.providers.computerGroups.length > 0
                spacing: 8
                SectionHeader { title: qsTr("Engines on your computers"); showAction: false }
                Repeater {
                    model: root.providers.computerGroups
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 4
                        TaosText {
                            text: modelData.title
                            font.pixelSize: Look.small
                            font.weight: Font.DemiBold
                            color: Look.textSecondary
                        }
                        CardGroup {
                            Repeater {
                                model: modelData.rows
                                delegate: ProviderRow {
                                    required property var modelData
                                    objectName: "computerEngine_" + modelData.name
                                    Layout.fillWidth: true
                                    row: modelData
                                    compact: root.compact
                                    selected: false
                                    onClicked: root.openEngine(modelData.name)
                                }
                            }
                        }
                    }
                }
            }

            // Available models catalogue (shared with Store)
            ColumnLayout {
                objectName: "availableSection"
                Layout.fillWidth: true
                visible: root.catalog.loaded
                spacing: 8
                SectionHeader {
                    title: qsTr("Available to download (%1)").arg(root.catalog.availableModels.length)
                    showAction: false
                }
                EmptyState {
                    Layout.fillWidth: true
                    visible: root.catalog.availableModels.length === 0
                    glyph: "search"
                    title: qsTr("No models match your search")
                }
                CardGroup {
                    visible: root.catalog.availableModels.length > 0
                    Repeater {
                        model: root.catalog.availableModels
                        delegate: CardRow {
                            required property var modelData
                            required property int index
                            objectName: "available_" + modelData.id
                            first: index === 0
                            title: modelData.name
                            detail: [modelData.compatLabel, modelData.size, modelData.description]
                                .filter(function(x) { return x && x.length > 0 }).join(" · ")
                            RowLayout {
                                spacing: 8
                                TaosText {
                                    visible: modelData.installed === true
                                    text: qsTr("Downloaded")
                                    font.pixelSize: Look.small
                                    font.weight: Font.DemiBold
                                    color: Look.success
                                }
                                PillButton {
                                    objectName: "downloadBtn_" + modelData.id
                                    visible: modelData.installed !== true && root.catalog.admin
                                    enabled: modelData.downloading !== true
                                    variant: "primary"
                                    glyph: "download"
                                    text: modelData.downloading
                                        ? qsTr("Downloading...")
                                        : (modelData.downloadError ? qsTr("Retry") : qsTr("Download"))
                                    onClicked: root.catalog.startDownload(modelData.id, modelData.variantId)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    FormSheet {
        id: deleteModelSheet
        objectName: "deleteModelSheet"
        property var target: ({})
        function ask(item) {
            target = item
            open()
        }
        title: qsTr("Delete %1?").arg(target.filename || "")
        TaosText {
            Layout.fillWidth: true
            text: deleteModelSheet.title
            wrapMode: Text.Wrap
            font.pixelSize: Look.heading
            font.weight: Font.Bold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        TaosText {
            Layout.fillWidth: true
            text: deleteModelSheet.target.size
                ? qsTr("This removes %1 (%2) from %3. You can download it again later.")
                      .arg(deleteModelSheet.target.filename || "", deleteModelSheet.target.size, deleteModelSheet.target.computer || root.catalog.controllerName)
                : qsTr("This removes %1 from %2. You can download it again later.")
                      .arg(deleteModelSheet.target.filename || "", deleteModelSheet.target.computer || root.catalog.controllerName)
            wrapMode: Text.Wrap
            font.pixelSize: Look.body
            color: Look.textSecondary
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            Item { Layout.fillWidth: true }
            PillButton {
                objectName: "deleteModelCancel"
                big: true
                text: qsTr("Cancel")
                onClicked: deleteModelSheet.dismiss()
            }
            PillButton {
                objectName: "deleteModelConfirm"
                big: true
                danger: true
                glyph: "trash"
                text: qsTr("Delete")
                onClicked: {
                    const id = deleteModelSheet.target.modelId
                    deleteModelSheet.close()
                    if (id)
                        root.catalog.deleteModel(id)
                }
            }
        }
    }
}
