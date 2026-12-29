// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The side column of an app: title, one round button, search, then the list. 336 px wide; the whole window when
// the window is narrow. Children go under the search box (give a list Layout.fillHeight). An optional second
// round button sits beside the search box (`filterGlyph`); `filterActive` paints it solid to say a filter is on,
// `filterItem` is that button (a menu's anchor) and `searchItem` the box, to give it the focus.
Rectangle {
    id: root
    default property alias content: slot.data
    property string title: ""
    property string actionGlyph: ""
    property string actionName: ""
    property string filterGlyph: ""
    property string filterName: ""
    property bool searchable: true
    property alias query: search.text
    property alias searchName: search.accessibleName
    property alias searchObjectName: search.objectName
    property alias searchPlaceholder: search.placeholderText
    readonly property Item searchItem: search
    property bool filterActive: false
    readonly property Item filterItem: filterLoader.item
    readonly property bool touch: Look.phoneRoom(Window.width)
    signal action()
    signal filter()

    implicitWidth: Look.isCompact(Window.width) ? Window.width : Look.sideWidth
    implicitHeight: 600
    color: Look.surface

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        anchors.topMargin: 12
        anchors.bottomMargin: 12
        spacing: 14
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 10
            Layout.rightMargin: 2
            spacing: 8
            TaosText {
                objectName: "sideTitle"
                Layout.fillWidth: true
                text: root.title
                elide: Text.ElideRight
                font.pixelSize: root.touch ? Look.phoneTitle : Look.sideTitle
                font.weight: Font.Bold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Loader {
                active: root.actionGlyph !== ""
                visible: active
                sourceComponent: RoundButton {
                    objectName: "sideAction"
                    glyph: root.actionGlyph
                    accessibleName: root.actionName
                    onClicked: root.action()
                }
            }
        }
        RowLayout {
            visible: root.searchable
            Layout.fillWidth: true
            spacing: 8
            SearchField { id: search; objectName: "sideSearch"; Layout.fillWidth: true }
            Loader {
                id: filterLoader
                active: root.filterGlyph !== ""
                visible: active
                sourceComponent: RoundButton {
                    objectName: "sideFilter"
                    size: search.implicitHeight
                    glyph: root.filterGlyph
                    primary: root.filterActive
                    accessibleName: root.filterName
                    onClicked: root.filter()
                }
            }
        }
        ColumnLayout {
            id: slot
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 2
        }
    }
}
