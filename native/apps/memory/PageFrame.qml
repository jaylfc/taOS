// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A page: a disc, its name and one line, then what is put in it, in a centred column that scrolls. The last
// change's failure or success is shown under the head, on every page.
Rectangle {
    id: root
    property var engine
    default property alias content: body.data
    property alias actions: end.data
    property string title: ""
    property string detail: ""
    property string glyph: ""
    property color discColor: Look.fillHue("blue")
    property real columnWidth: Look.readWidth
    property bool headShown: true // off where a narrow window is given over to one thing
    readonly property bool compact: Look.isCompact(Window.width)

    color: Look.ground

    Flickable {
        id: scroll
        objectName: "pageScroll"
        anchors.fill: parent
        contentHeight: column.implicitHeight + column.y + Look.space6
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        C.ScrollBar.vertical: TaosScrollBar {}

        ColumnLayout {
            id: column
            x: Math.round((scroll.width - width) / 2)
            y: root.compact ? Look.space4 : 44
            width: Math.min(root.columnWidth, scroll.width - 2 * (root.compact ? Look.space4 : Look.space5))
            spacing: Look.space5

            RowLayout {
                Layout.fillWidth: true
                visible: root.headShown
                spacing: Look.space4
                Rectangle {
                    implicitWidth: root.compact ? 48 : Look.discHead
                    implicitHeight: implicitWidth
                    radius: width / 2
                    color: root.discColor
                    Accessible.ignored: true
                    Glyph { anchors.centerIn: parent; name: root.glyph; size: parent.width * 0.46; stroke: 2
                            color: Look.avatarInk }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    TaosText {
                        objectName: "pageTitle"
                        Layout.fillWidth: true
                        text: root.title
                        wrapMode: Text.Wrap
                        font.pixelSize: Look.pageTitle
                        font.weight: Font.Bold
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    TaosText {
                        objectName: "pageLine"
                        Layout.fillWidth: true
                        visible: text !== ""
                        text: root.detail
                        wrapMode: Text.Wrap
                        font.pixelSize: Look.line
                        color: Look.textSecondary
                        Accessible.ignored: false
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text
                    }
                }
                RowLayout { id: end; spacing: Look.space2 }
            }

            NoteCard {
                objectName: "actionError"
                visible: root.engine !== undefined && root.engine.actionError !== ""
                tone: "danger"
                glyph: "alert"
                title: visible ? root.engine.actionError : ""
            }
            NoteCard {
                objectName: "actionNotice"
                visible: root.engine !== undefined && root.engine.notice !== ""
                tone: "success"
                glyph: "check-circle"
                title: visible ? root.engine.notice : ""
            }

            ColumnLayout {
                id: body
                Layout.fillWidth: true
                spacing: Look.space5
            }
        }
    }
}
