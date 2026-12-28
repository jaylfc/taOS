// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// The narrow window, above the page: on a phone the title with a way to Installed, then search and the sections as
// pills.
Item {
    id: root
    property var app
    readonly property Item searchItem: box
    readonly property bool onPhone: Look.phoneRoom(Window.width)
    implicitHeight: column.implicitHeight + Look.space3 + Look.space1

    Column {
        id: column
        x: root.onPhone ? Look.space4 : Look.space3
        y: Look.space3
        width: root.width - 2 * x
        spacing: root.onPhone ? Look.storeIconGap : Look.space2

        Item {
            visible: root.onPhone
            width: parent.width
            height: Look.minHit
            TaosText {
                anchors { left: parent.left; leftMargin: Look.space1; right: toInstalled.left; verticalCenter: parent.verticalCenter }
                text: qsTr("Store")
                elide: Text.ElideRight
                font.pixelSize: Look.phoneTitle
                font.weight: Font.Bold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            RoundButton {
                id: toInstalled
                objectName: "installedButton"
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                glyph: "download"
                accessibleName: qsTr("Installed")
                onClicked: root.app.go("installed")
            }
        }
        SearchField {
            id: box
            objectName: "searchNarrow"
            width: parent.width
            placeholderText: qsTr("Search the Store")
            accessibleName: qsTr("Search the Store")
            text: root.app.query
            onTextChanged: root.app.search(text)
        }
        Flickable {
            id: pillFlick
            objectName: "sectionPills"
            readonly property bool onPhone: Look.phoneRoom(Window.width)
            width: parent.width; height: onPhone ? Look.minHit : 30
            contentWidth: pillRow.implicitWidth; clip: true; flickableDirection: Flickable.HorizontalFlick

            function pillsOf(row) { return Array.from(row.children).filter(c => c.checkable === true) }
            // On a phone the row has to say there is more: the gap is opened just far enough that the pill cut by
            // the right edge shows 40 to 60 percent of itself. From the pills' own widths, whatever the font.
            function gap(row, room) {
                const base = 6
                const w = pillsOf(row).map(p => p.width)
                if (!onPhone || w.reduce((a, b) => a + b + base, -base) <= room) return base
                let best = 0, before = 0
                for (let k = 1; k < w.length; ++k) {
                    before += w[k - 1]
                    const least = Math.max(base, (room - 0.6 * w[k] - before) / k)
                    if (least <= (room - 0.4 * w[k] - before) / k && (best === 0 || least < best)) best = least
                }
                return best || base
            }
            // On a phone the selected pill is brought fully into view, with a part of its neighbour beyond it. Once a
            // finger has moved the row it stays where it was put, until another section is chosen.
            property bool moved: false
            onDragStarted: moved = true
            function reveal() {
                if (!onPhone || moved) return
                pillRow.forceLayout()
                const all = pillsOf(pillRow)
                const i = all.findIndex(p => p.checked)
                if (i < 0) return
                const p = all[i], end = Math.max(0, pillRow.implicitWidth - width)
                const peek = (n) => all[n] ? pillRow.spacing + all[n].width / 2 : 0
                if (p.x + p.width > contentX + width)
                    contentX = Math.min(end, p.x, p.x + p.width + peek(i + 1) - width)
                else if (p.x < contentX)
                    contentX = Math.max(0, p.x + p.width - width, p.x - peek(i - 1))
            }
            // later, so that the row has its new pills and widths: at start the catalogue brings the pills, and the
            // selected one is wider than it was
            onContentWidthChanged: Qt.callLater(reveal)
            onWidthChanged: Qt.callLater(reveal)
            Connections { target: root.app; function onSectionChanged() { pillFlick.moved = false; Qt.callLater(pillFlick.reveal) } }

            Row {
                id: pillRow; spacing: pillFlick.gap(pillRow, pillFlick.width)
                Repeater {
                    model: root.app.sectionDefs
                    delegate: Pill { required property var modelData; text: modelData.title; checked: root.app.section === modelData.id
                                     onClicked: root.app.go(modelData.id) }
                }
            }
        }
    }
}
