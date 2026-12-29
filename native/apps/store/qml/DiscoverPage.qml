// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Discover: the curated pick, then the shelves as rows in as many columns as fit (web apps as large icons), then themes.
Item {
    id: page
    property var engine
    signal openDetail(string id)
    signal gotoSection(string section)
    readonly property var disc: visible && engine.revision >= 0 ? engine.discoverPage() : ({ hero: ({}), shelves: [] })
    readonly property var hero: disc.hero ? disc.hero : ({})
    readonly property bool hasHero: hero.id !== undefined
    readonly property var themes: visible && engine.revision >= 0 ? engine.themes.themes : []
    readonly property bool empty: !hasHero && disc.shelves.length === 0
    readonly property bool phone: width < Look.storeHeroSplit
    readonly property bool underHeader: Window.width < Look.storeNarrow
    readonly property real gutter: phone ? Look.storeGutterPhone : Look.storeGutter
    // web apps come second, after what is popular; the rest keep the engine's order
    readonly property var shelves: {
        const s = disc.shelves.slice()
        const i = s.findIndex(x => x.id === "webapps")
        if (i > 1) s.splice(1, 0, s.splice(i, 1)[0])
        return s
    }

    StableModel { id: shelvesStable; source: page.shelves }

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
            spacing: Look.storeShelfGap

            // ---- loading, in the shape of the page
            ColumnLayout {
                visible: page.empty && page.engine.loading
                objectName: "discoverSkeleton"
                Layout.fillWidth: true; Layout.topMargin: page.underHeader ? Look.space2 : Look.storeTop; spacing: Look.space4
                Skeleton { Layout.fillWidth: true; Layout.preferredHeight: page.phone ? Look.storeHeroStacked : Look.storeHeroHeight; radius: Look.storeHeroRadius }
                Skeleton { Layout.preferredWidth: Look.storeSkelTitle; Layout.preferredHeight: Look.storeSkelTitleHeight }
                Repeater {
                    model: 4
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
                visible: page.empty && !page.engine.loading
                Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 80
                glyph: "inbox"
                title: qsTr("Nothing to show yet")
                detail: qsTr("The catalogue is empty. Add a website from Web apps, or connect this device to a controller and try again.")
            }

            DiscoverHero {
                visible: page.hasHero
                objectName: "hero"
                Layout.fillWidth: true; Layout.topMargin: page.underHeader ? Look.space1 : Look.storeTop
                engine: page.engine
                entry: page.hero
                onOpen: page.openDetail(page.hero.id)
            }

            Repeater {
                model: shelvesStable.value
                delegate: ColumnLayout {
                    id: shelf
                    required property var modelData
                    required property int index
                    readonly property bool icons: modelData.id === "webapps"
                    objectName: "shelf-" + modelData.id
                    Layout.fillWidth: true
                    Layout.topMargin: !page.hasHero && shelf.index === 0 ? Look.storeTop : 0   // no hero above: keep the page's top margin
                    spacing: Look.phoneRoom(Window.width) ? Look.space2 : Look.space1   // See all keeps its touch reach
                    SectionHeader {
                        Layout.fillWidth: true
                        title: shelf.modelData.title
                        strong: true
                        showAction: true
                        onAction: page.gotoSection(shelf.modelData.section)
                    }
                    Loader {
                        Layout.fillWidth: true
                        sourceComponent: shelf.icons ? iconShelf : rowShelf
                    }
                    Component {
                        id: rowShelf
                        CompactGrid {
                            engine: page.engine; items: shelf.modelData.items; tag: "disc"
                            onOpenDetail: (id) => page.openDetail(id)
                        }
                    }
                    Component {
                        id: iconShelf
                        IconRow {
                            items: shelf.modelData.items; tag: "disc"
                            onOpenDetail: (id) => page.openDetail(id)
                        }
                    }
                }
            }

            ThemeShelf {
                visible: page.themes.length > 0
                Layout.fillWidth: true
                themes: page.themes
                onChosen: page.gotoSection("themes")
            }
            Item { Layout.preferredHeight: Look.space5 }
        }
    }
}
