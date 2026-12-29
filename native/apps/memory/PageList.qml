// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The side column: the pages, each with one live line.
SideList {
    id: root
    objectName: "pageList"
    property var engine
    readonly property bool compact: Look.isCompact(Window.width)
    signal chosen(string page)

    title: qsTr("Memory")
    searchable: false

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 2
        Repeater {
            model: root.engine.pages.length
            PickRow {
                required property int index
                readonly property var entry: root.engine.pages[index] || ({})
                objectName: "page_" + entry.id
                title: entry.title || ""
                detail: entry.line || ""
                glyph: entry.glyph || ""
                hue: entry.color || "blue"
                opens: root.compact
                selected: !root.compact && root.engine.page === entry.id
                onClicked: root.chosen(entry.id)
            }
        }
    }
    Item { Layout.fillHeight: true }
}
