// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0
import "Words.js" as Words

// One app in a list: icon, name, one line, where it comes from (when the list asks for it), and its Get button. A hairline parts it from the row above. The whole row
// opens the app's page; the button does its own action.
C.ItemDelegate {
    id: root
    property var engine
    property var entry: ({})
    property bool ruled: false
    property bool showSource: false
    readonly property string name: entry.name ? entry.name : ""
    readonly property string tagline: Words.line(entry)
    readonly property string source: showSource ? Words.source(entry, qsTr("Web app"), qsTr("Runs on your controller")) : ""
    signal open()
    signal review()

    implicitHeight: Math.max(Look.storeRow, words.implicitHeight + Look.space4)   // never shorter than its words (large type)
    padding: 0
    topPadding: 0; bottomPadding: 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: name
    Accessible.description: source !== "" ? tagline + ", " + source : tagline
    Accessible.onPressAction: root.open()
    onClicked: root.open()
    Keys.onReturnPressed: root.open()
    Keys.onEnterPressed: root.open()

    background: Rectangle {
        radius: Look.radiusRow
        color: root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
        Behavior on color { ColorAnimation { duration: Look.fast; easing.type: Look.ease } }
        Rectangle { visible: root.ruled; x: Look.storeCellPad; width: parent.width - 2 * x; height: 1; color: Look.hairline }
    }
    contentItem: Item {
        AppTile {
            id: tile
            x: Look.storeCellPad
            anchors.verticalCenter: parent.verticalCenter
            size: Look.storeRowIcon
            plate: true
            name: root.name
            letter: root.entry.letter ? root.entry.letter : ""
            iconUrl: root.entry.iconUrl ? root.entry.iconUrl : ""
        }
        Column {
            id: words
            anchors.left: tile.right; anchors.leftMargin: Look.storeIconGap
            anchors.right: action.left; anchors.rightMargin: Look.space3
            anchors.verticalCenter: parent.verticalCenter
            TaosText { width: parent.width; text: root.name; elide: Text.ElideRight
                       font.pixelSize: Look.title; font.weight: Font.DemiBold }
            TaosText { width: parent.width; text: root.tagline; elide: Text.ElideRight
                       font.pixelSize: Look.line; color: Look.textSecondary }
            TaosText { visible: root.source !== ""; width: parent.width; text: root.source; elide: Text.ElideRight
                       font.pixelSize: Look.small; color: Look.textSecondary }
        }
        GetButton {
            id: action
            anchors.right: parent.right; anchors.rightMargin: Look.storeCellPad
            anchors.verticalCenter: parent.verticalCenter
            engine: root.engine
            entry: root.entry
            onReview: root.review()
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
