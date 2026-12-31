// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One app: what it is, what it asks for, and its install state with a clear reason when something goes wrong. A
// question (consent) or a failure sits right under Get, where the person is looking.
Item {
    id: page
    property var engine
    property string appId: ""
    signal back()
    signal gotoSection(string section)
    readonly property var e: engine.revision >= 0 ? engine.app(appId) : ({})
    readonly property var st: engine.revision >= 0 ? engine.installState(appId) : ({})
    readonly property var asks: engine.revision >= 0 ? engine.asks(appId) : []
    readonly property bool known: e.id !== undefined
    // what the row of facts and the fit line already say is not said a second time
    readonly property var moreAsks: asks.filter(r => [facts.memory, facts.space, facts.licence, e.fitText].indexOf(r.value) < 0)
    readonly property string kindText: e.kind === "webapp" ? qsTr("Web app") : e.kind === "model" ? qsTr("Model") : e.kind === "agent" ? qsTr("Agent framework")
                                       : e.kind === "plugin" ? qsTr("Controller plugin") : e.kind === "desktopplugin" ? qsTr("taOS plugin")
                                       : e.kind === "mcp" ? qsTr("Tool server") : qsTr("App")
    readonly property string category: e.categoryLabel ? e.categoryLabel : ""
    property string variant: ""
    onAppIdChanged: { looking.restart(); variant = ""; engine.loadDetail(appId); scroll.contentItem.contentY = 0 }
    Component.onCompleted: engine.loadDetail(appId)
    Timer { id: looking; interval: 1000; running: true }   // a program of Flathub or Debian is looked up first
    Keys.onEscapePressed: page.back()

    MoveToGroupDialog { id: mover; engine: page.engine }

    component Head: TaosText {
        font.pixelSize: Look.title
        font.weight: Font.DemiBold
        Accessible.ignored: false
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }

    C.ScrollView {
        id: scroll
        C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
        C.ScrollBar.horizontal.interactive: Look.phoneRoom(Window.width) ? false : undefined
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            id: col
            readonly property real gutter: scroll.availableWidth < Look.storeHeroSplit ? Look.storeGutterPhone : Look.storeGutter
            x: Math.max(gutter, (scroll.availableWidth - width) / 2)
            width: Math.min(scroll.availableWidth - gutter * 2, Look.storeDetailMax)
            spacing: Look.space5

            RoundButton {
                objectName: "backButton"
                glyph: "arrow-left"
                accessibleName: qsTr("Back to the list")
                Layout.topMargin: Look.space4 + Look.space1
                Layout.leftMargin: -Look.space2
                Layout.bottomMargin: -Look.space2
                onClicked: page.back()
            }

            TaosText {
                visible: !page.known && !looking.running
                text: qsTr("That app is not in the catalogue."); color: Look.textSecondary
            }

            DetailHead {
                visible: page.known
                Layout.fillWidth: true
                engine: page.engine
                entry: page.e
                pick: page.variant
            }
            TaosText {
                visible: page.e.kind === "sysapp"
                objectName: "installLater"
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: qsTr("Installing from here comes with a later update.")
                color: Look.textSecondary
                Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
            }
            // ---- consent (Docker, or a licence the controller asks you to accept)
            ConsentBlock { engine: page.engine; e: page.e; st: page.st; appId: page.appId; Layout.fillWidth: true }

            // ---- failure, in words
            Rectangle {
                visible: page.st.state === "failed"
                objectName: "failureCard"
                Layout.fillWidth: true
                implicitHeight: failCol.implicitHeight + 28
                radius: Look.storeCoverRadius
                color: Look.tint(Look.danger, 0.10)
                ColumnLayout {
                    id: failCol
                    anchors { fill: parent; margins: 14 }
                    spacing: Look.space2
                    Accessible.role: Accessible.AlertMessage
                    Accessible.name: page.st.error ? page.st.error : ""
                    TaosText { text: qsTr("That did not work"); font.weight: Font.DemiBold }
                    TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; text: page.st.error ? page.st.error : ""; font.pixelSize: Look.line }
                    PillButton { text: qsTr("Dismiss"); big: true; compact: true; onClicked: page.engine.dismiss(page.appId) }
                }
            }

            Facts { id: facts; visible: page.known && facts.facts.length > 0; entry: page.e; Layout.fillWidth: true }

            // ---- about
            ColumnLayout {
                visible: page.known && !!page.e.description
                Layout.fillWidth: true
                spacing: 6
                Head { text: qsTr("About") }
                TaosText {
                    Layout.fillWidth: true; Layout.maximumWidth: Look.readWidth; wrapMode: Text.Wrap
                    text: page.e.description ? page.e.description : ""
                    font.pixelSize: Look.bodyLarge
                    lineHeight: 1.4
                    color: Look.textSecondary
                }
                TaosText { visible: !!page.e.categoryLabel; text: page.kindText + "  ·  " + page.category.charAt(0).toUpperCase() + page.category.slice(1)
                           font.pixelSize: Look.small; color: Look.textTertiary }
            }

            // ---- model variant picker
            ColumnLayout {
                visible: page.known && page.e.modelVariants !== undefined && page.e.modelVariants.length > 1 && !page.e.installed
                Layout.fillWidth: true; spacing: 6
                Head { text: qsTr("Version to download") }
                TaosCombo {
                    id: variantBox
                    objectName: "variantBox"
                    Layout.fillWidth: true; Layout.maximumWidth: 360   // never wider than the page (a phone-width window)
                    model: page.e.modelVariants ? [{ id: "", label: qsTr("Best for this device (automatic)") }].concat(page.e.modelVariants.map(v => ({ id: v.id, label: v.name + (v.sizeText ? "  " + v.sizeText : "") + (v.fitText ? "  ·  " + v.fitText : "") }))) : []
                    textRole: "label"
                    onActivated: (i) => page.variant = model[i].id
                    accessibleName: qsTr("Version to download")
                }
            }

            // ---- taOS plugin: where it shows up and what it asks for
            PluginFacts { e: page.e; known: page.known; Layout.fillWidth: true }

            // ---- container app: where it lives, move, licence, updates
            GroupSection { engine: page.engine; e: page.e; st: page.st; appId: page.appId; known: page.known; moveDialog: mover; Layout.fillWidth: true }

            // ---- what it asks for
            ColumnLayout {
                visible: page.known && page.moreAsks.length > 0
                Layout.fillWidth: true; spacing: 6
                Head { text: qsTr("What it needs") }
                Repeater {
                    model: page.moreAsks
                    delegate: Item {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true; Layout.maximumWidth: Look.readWidth
                        implicitHeight: Math.max(40, v.implicitHeight + 20)
                        Accessible.role: Accessible.StaticText
                        Accessible.name: modelData.label + ": " + modelData.value
                        Rectangle { width: parent.width; height: 1; color: Look.hairline; visible: index > 0 }
                        TaosText { anchors.verticalCenter: parent.verticalCenter; width: 110; elide: Text.ElideRight
                                   text: modelData.label; color: Look.textSecondary }
                        TaosText { id: v; x: 120; width: parent.width - x; anchors.verticalCenter: parent.verticalCenter
                                   text: modelData.value; wrapMode: Text.Wrap; font.features: { "tnum": 1 } }
                    }
                }
            }

            // ---- web app: your copies
            ColumnLayout {
                visible: page.known && page.e.kind === "webapp" && page.e.instanceRows !== undefined && page.e.instanceRows.length > 0
                Layout.fillWidth: true; spacing: 6
                Head { text: qsTr("You have %1").arg(page.e.instanceRows ? page.e.instanceRows.length : 0) }
                Repeater {
                    model: page.e.instanceRows ? page.e.instanceRows : []
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true; Layout.maximumWidth: Look.readWidth; spacing: Look.space3
                        TaosText { text: modelData.name; Layout.fillWidth: true; elide: Text.ElideRight; font.weight: Font.DemiBold }
                        TaosText { text: modelData.sizeText + "  ·  " + modelData.lastUsedText; color: Look.textSecondary; font.pixelSize: Look.small
                                   Layout.maximumWidth: parent.width / 2; elide: Text.ElideRight }
                        PillButton { text: qsTr("Open"); big: true; compact: true; onClicked: page.engine.webapps.launch(modelData.id)
                                     accessibleName: qsTr("Open %1").arg(modelData.name) }
                    }
                }
                PillButton { text: qsTr("Manage in Apps"); big: true; compact: true; onClicked: page.gotoSection("apps") }
            }

            Item { Layout.preferredHeight: Look.space5 }
        }
    }
}
