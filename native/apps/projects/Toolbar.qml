// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The bar above the board: the project's name with a live dot, Kanban or Lanes, the lane grouping, filters,
// search, the project's members and "New card".
Item {
    id: root
    required property var engine
    property alias search: searchField
    function openFilters() { filterPop.open() }
    signal newCardRequested()
    signal paletteRequested()
    signal membersRequested()
    implicitHeight: 56
    objectName: "toolbar"

    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.hairline }

    RowLayout {
        anchors { fill: parent; leftMargin: 16; rightMargin: 14 }
        spacing: 10
        TaosText {
            text: root.engine.selectedProjectName !== "" ? root.engine.selectedProjectName : qsTr("Project")
            font.pixelSize: Look.heading
            font.weight: Font.DemiBold
            elide: Text.ElideRight
            Layout.maximumWidth: 280
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        Rectangle {
            id: dot
            objectName: "liveDot"
            implicitWidth: 8; implicitHeight: 8; radius: 4
            visible: !root.engine.myWork
            color: root.engine.live ? Look.success : root.engine.reconnecting || root.engine.stale ? Look.warning : Look.textTertiary
            Accessible.role: Accessible.StaticText
            Accessible.name: root.engine.live ? qsTr("Live") : root.engine.reconnecting ? qsTr("Reconnecting") : qsTr("Not live")
            SequentialAnimation on opacity {
                running: root.engine.live && !Look.reduceMotion
                loops: Animation.Infinite
                NumberAnimation { from: 1; to: 0.45; duration: 1400; easing.type: Easing.InOutSine }
                NumberAnimation { from: 0.45; to: 1; duration: 1400; easing.type: Easing.InOutSine }
            }
        }
        TaosText {
            visible: root.engine.reconnecting
            text: qsTr("Reconnecting")
            color: Look.warning
            font.pixelSize: Look.small
        }
        Item { Layout.fillWidth: true }

        Segmented {
            visible: !root.engine.myWork
            accessibleName: qsTr("View")
            model: [{id: "kanban", text: qsTr("Kanban"), glyph: "columns"}, {id: "lanes", text: qsTr("Lanes"), glyph: "rows"}]
            currentId: root.engine.viewMode
            onActivated: (id) => root.engine.viewMode = id
        }
        TaosCombo {
            visible: root.engine.viewMode === "lanes" && !root.engine.myWork
            accessibleName: qsTr("Group lanes by")
            implicitWidth: 130
            textRole: "text"; valueRole: "id"
            model: [{id: "assignee", text: qsTr("By holder")}, {id: "parent", text: qsTr("By parent")}, {id: "label", text: qsTr("By label")}, {id: "priority", text: qsTr("By priority")}]
            currentIndex: Math.max(0, ["assignee", "parent", "label", "priority"].indexOf(root.engine.groupBy))
            onActivated: root.engine.groupBy = currentValue
        }
        C.AbstractButton {
            id: filterBtn
            objectName: "filterButton"
            implicitHeight: 32
            implicitWidth: frow.implicitWidth + 22
            hoverEnabled: true
            focusPolicy: Qt.StrongFocus
            Accessible.role: Accessible.Button
            Accessible.name: root.engine.activeFilterCount > 0 ? qsTr("Filters, %1 active").arg(root.engine.activeFilterCount) : qsTr("Filters")
            onClicked: filterPop.opened ? filterPop.close() : filterPop.open()
            background: Rectangle {
                radius: Look.radiusControl
                color: root.engine.activeFilterCount > 0 ? Look.tint(Look.accent, 0.14) : filterBtn.hovered ? Look.hover : Look.field
                border.width: filterBtn.visualFocus ? 2 : 1
                border.color: filterBtn.visualFocus ? Look.focusRing : root.engine.activeFilterCount > 0 ? Look.tint(Look.accent, 0.45) : Look.hairline
            }
            contentItem: RowLayout {
                id: frow
                spacing: 6
                Glyph { name: "filter"; size: 14; stroke: 1.9; color: root.engine.activeFilterCount > 0 ? Look.accent : Look.textSecondary }
                TaosText { text: qsTr("Filter"); font.pixelSize: Look.body; font.weight: Font.Medium
                           color: root.engine.activeFilterCount > 0 ? Look.text : Look.textSecondary }
                TaosText { visible: root.engine.activeFilterCount > 0; text: root.engine.activeFilterCount
                           font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.accent }
            }
            C.Popup {
                id: filterPop
                objectName: "filterPop"
                y: parent.height + 6
                x: parent.width - width
                width: 340
                padding: 14
                modal: false
                closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutsideParent
                background: Rectangle { radius: Look.radiusCard; color: Look.ground; border.width: 1; border.color: Look.hairline }
                contentItem: FilterPanel { engine: root.engine }
            }
        }
        TaosField {
            id: searchField
            objectName: "searchField"
            Layout.preferredWidth: 200
            placeholderText: qsTr("Search cards")
            accessibleName: qsTr("Search cards")
            text: root.engine.filterSearch
            onTextEdited: root.engine.setSearch(text)
            Keys.onEscapePressed: { text = ""; root.engine.setSearch(""); focus = false }
        }
        TaosButton {
            objectName: "membersButton"
            text: qsTr("Members")
            glyph: "users"
            visible: !root.engine.myWork && root.engine.selectedProjectId !== ""
            accessibleName: qsTr("Members and invites")
            onClicked: root.membersRequested()
        }
        TaosButton {
            objectName: "newCardButton"
            text: qsTr("New card")
            glyph: "plus"
            variant: "primary"
            visible: !root.engine.myWork
            enabled: root.engine.actionsEnabled
            onClicked: root.newCardRequested()
        }
    }
}
