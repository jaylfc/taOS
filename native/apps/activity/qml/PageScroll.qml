// SPDX-License-Identifier: AGPL-3.0-or-later
// The scrolling body of a page: its title (with Back on a phone), then what is put inside it. Keyboard focus that
// moves out of view is brought back into it.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

Flickable {
    id: flick
    default property alias content: column.data
    property string title: ""
    property bool phone: false
    signal back()
    readonly property int pad: phone ? Look.space4 : Look.space6 + Look.space1
    contentWidth: width
    contentHeight: column.implicitHeight + Look.space4 + Look.space5
    boundsBehavior: Flickable.StopAtBounds
    clip: true
    TaosScrollBar.vertical: TaosScrollBar {}

    function reveal(item) {
        for (var p = item; p; p = p.parent)
            if (p === column) {
                var y = item.mapToItem(flick.contentItem, 0, 0).y
                if (y < flick.contentY) flick.contentY = Math.max(0, y - Look.space4)
                else if (y + item.height > flick.contentY + flick.height)
                    flick.contentY = Math.min(flick.contentHeight - flick.height, y + item.height - flick.height + Look.space4)
                return
            }
    }
    Connections {
        target: flick.Window.window
        function onActiveFocusItemChanged() {
            const f = flick.Window.window ? flick.Window.window.activeFocusItem : null
            if (f) flick.reveal(f)
        }
    }

    ColumnLayout {
        id: column
        x: Math.max(flick.pad, (flick.width - width) / 2)
        y: Look.space4
        width: Math.min(flick.width - 2 * flick.pad, Look.contentMax)
        spacing: Look.space3
        RowLayout {
            visible: flick.title !== ""
            Layout.fillWidth: true
            spacing: Look.space3
            Loader {
                active: flick.phone
                visible: active
                sourceComponent: RoundButton {
                    objectName: "backButton"
                    glyph: "chevron-left"
                    accessibleName: qsTr("Back")
                    onClicked: flick.back()
                }
            }
            TaosText {
                Layout.fillWidth: true
                text: flick.title
                elide: Text.ElideRight
                font.pixelSize: Look.pageTitle
                font.weight: Font.Bold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
        }
    }
}
