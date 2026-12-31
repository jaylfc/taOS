// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A section of the catalogue: a title, category chips and the entries as rows in as many columns as fit. "Show more"
// reveals the rest in steps.
Item {
    id: page
    StableModel { id: chipsStable; source: page.chips }
    property var engine
    property string section: "apps"
    property string title: ""
    property string blurb: ""
    property string query: ""
    property string chip: "all"
    property int step: 48
    property int limit: step
    signal openDetail(string id)
    signal addWebsite()
    readonly property var chips: visible && engine.revision >= 0 ? engine.chips(section) : []
    readonly property var rows: visible && engine.revision >= 0 ? engine.list(section, query, chip) : []
    readonly property bool phone: width < Look.storeHeroSplit
    readonly property real gutter: phone ? Look.storeGutterPhone : Look.storeGutter
    readonly property bool appsPage: section === "apps"
    onSectionChanged: { chip = "all"; limit = step }
    onChipChanged: limit = step
    onQueryChanged: limit = step

    C.ScrollView {
        id: scroll
        C.ScrollBar.vertical.interactive: Look.phoneRoom(Window.width) ? false : undefined
        C.ScrollBar.horizontal.interactive: Look.phoneRoom(Window.width) ? false : undefined
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            width: Math.min(scroll.availableWidth - page.gutter * 2, Look.contentMax - 2 * Look.storeCellPad)
            x: Math.max(page.gutter, (scroll.availableWidth - width) / 2)
            spacing: Look.space4

            ColumnLayout {
                Layout.fillWidth: true; Layout.topMargin: Window.width < Look.storeNarrow ? Look.space2 : Look.storeTop
                spacing: Look.space2
                RowLayout {
                    spacing: Look.space2
                    Layout.fillWidth: true
                    TaosText { text: page.title; font.pixelSize: Look.pageTitle; font.weight: Font.Bold
                               Layout.maximumWidth: page.width - 2 * page.gutter - Look.storeCountRoom; elide: Text.ElideRight   // room for the count
                               Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
                    TaosText {
                        visible: page.rows.length > 0
                        text: qsTr("%1 shown").arg(page.rows.length)
                        color: Look.textSecondary; font.pixelSize: Look.body; font.features: { "tnum": 1 }
                        Layout.alignment: Qt.AlignBottom; Layout.bottomMargin: 3
                    }
                    Item { Layout.fillWidth: true }
                    TaosButton {
                        visible: page.appsPage
                        objectName: "addWebsiteButton"
                        text: qsTr("Add website")
                        glyph: "plus"
                        variant: "primary"
                        accessibleName: qsTr("Add any website as a web app")
                        Layout.alignment: Qt.AlignBottom
                        onClicked: page.addWebsite()
                    }
                }
                TaosText {
                    visible: page.blurb !== ""
                    Layout.fillWidth: true; text: page.blurb; wrapMode: Text.Wrap
                    color: Look.textSecondary; font.pixelSize: Look.body
                }
                Flow {
                    Layout.fillWidth: true; Layout.topMargin: Look.space1
                    spacing: Look.space2
                    visible: page.chips.length > 1
                    Repeater {
                        model: chipsStable.value
                        delegate: Pill {
                            required property var modelData
                            text: modelData.label + "  " + modelData.count
                            checked: page.chip === modelData.id
                            onClicked: page.chip = modelData.id
                        }
                    }
                }
            }

            NoBrowserBanner { web: page.engine.webapps; Layout.fillWidth: true; visible: page.appsPage && web && !web.browserAvailable }
            WebAppInstances { visible: page.appsPage && mine.length > 0; engine: page.engine; query: page.query; Layout.fillWidth: true }

            CompactGrid {
                visible: page.rows.length > 0
                objectName: "list-" + page.section
                Layout.fillWidth: true; Layout.preferredHeight: visible ? implicitHeight : 0
                engine: page.engine; showSource: page.appsPage || page.section === "search"; items: visible ? page.rows : []; maxItems: page.limit; tag: "row"
                onOpenDetail: (id) => page.openDetail(id)
            }
            PillButton {
                visible: page.rows.length > page.limit
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Show %1 more").arg(Math.min(page.step, page.rows.length - page.limit))
                big: true
                onClicked: page.limit += page.step
            }

            // loading, in the shape of the page
            ColumnLayout {
                visible: page.rows.length === 0 && page.engine.loading
                Layout.fillWidth: true
                spacing: Look.space5 - 2
                Repeater {
                    model: 6
                    delegate: RowLayout {
                        Layout.fillWidth: true; spacing: Look.storeIconGap
                        Skeleton { Layout.preferredWidth: Look.storeRowIcon; Layout.preferredHeight: Look.storeRowIcon; radius: Look.radius12 }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: Look.space2
                            Skeleton { Layout.preferredWidth: Look.storeSkelName; Layout.preferredHeight: Look.storeSkelNameHeight }
                            Skeleton { Layout.preferredWidth: Look.storeSkelLine; Layout.preferredHeight: Look.storeSkelLineHeight }
                        }
                    }
                }
            }
            EmptyState {
                visible: page.rows.length === 0 && !page.engine.loading
                Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 60
                glyph: "inbox"
                title: page.query !== "" ? qsTr("Nothing matches") : qsTr("Nothing here")
                detail: page.query !== "" ? qsTr("No item here matches “%1”. Try fewer words.").arg(page.query)
                        : page.section === "updates" ? qsTr("Everything installed is up to date.")
                        : page.engine.errorText !== "" ? page.engine.errorText
                        : qsTr("This section is empty. Try again once the controller has answered.")
            }
            Item { Layout.preferredHeight: Look.space5 }
        }
    }
}
