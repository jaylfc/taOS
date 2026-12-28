// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One line of the Activity tab: a day heading, or an entry with the glyph of its kind, the person's name, the plain
// words and, for a card the board knows, the card's title. A row about a card opens that card (press, Enter or
// Space); a row without one cannot be pressed. Colours, sizes and spaces come from Look.
C.ItemDelegate {
    id: root
    required property var entry    // {day} for a heading; {person, kind, kindWord, cardId, at} for an entry
    required property var board    // BoardEngine: selectCard(id) opens the card, cardInfo(id) names it
    required property bool narrow
    required property bool mid
    required property int edge
    signal opened(string cardId)

    readonly property bool heading: root.entry.day !== ""
    readonly property bool opens: !root.heading && root.entry.cardId !== ""
    property string cardTitle: ""
    function readCard() {
        const info = root.opens && root.board ? root.board.cardInfo(root.entry.cardId) : ({})
        root.cardTitle = info.title !== undefined ? info.title : ""
    }
    onEntryChanged: readCard()
    Component.onCompleted: readCard()
    Connections {
        target: root.board
        function onCountsChanged() { root.readCard() }
    }

    objectName: root.heading ? "activityDay" : "activityRow"
    enabled: root.opens
    hoverEnabled: true
    focusPolicy: root.opens ? Qt.StrongFocus : Qt.NoFocus
    implicitHeight: root.heading ? (root.narrow ? 40 : 36)
                                 : Math.max(root.narrow ? Look.minHit : 40, content.implicitHeight + 2 * Look.space2)
    leftPadding: root.edge
    rightPadding: root.edge
    topPadding: 0
    bottomPadding: 0
    Accessible.role: root.heading ? Accessible.Heading : Accessible.ListItem
    Accessible.name: root.heading ? root.entry.day
                   : root.cardTitle !== "" ? qsTr("%1: %2, %3").arg(root.entry.person).arg(root.entry.kindWord).arg(root.cardTitle)
                   : qsTr("%1: %2").arg(root.entry.person).arg(root.entry.kindWord)

    onClicked: if (root.opens) root.opened(root.entry.cardId)
    Keys.onReturnPressed: (e) => { if (root.opens) root.opened(root.entry.cardId); else e.accepted = false }
    Keys.onEnterPressed: (e) => { if (root.opens) root.opened(root.entry.cardId); else e.accepted = false }

    background: Rectangle {
        visible: !root.heading
        x: root.edge - Look.space2
        width: parent.width - 2 * (root.edge - Look.space2)
        radius: Look.radiusControl
        color: root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
        Behavior on color { ColorAnimation { duration: Look.fast } }
    }

    contentItem: Item {
        implicitHeight: root.heading ? dayText.implicitHeight : content.implicitHeight

        TaosText {
            id: dayText
            visible: root.heading
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Look.space1
            text: root.entry.day
            font.pixelSize: Look.small
            font.weight: Font.DemiBold
            color: Look.textSecondary
            elide: Text.ElideRight
        }

        RowLayout {
            id: content
            visible: !root.heading
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: Look.space3

            Glyph {
                objectName: "kindGlyph"
                Layout.alignment: Qt.AlignVCenter
                name: root.glyphFor(root.entry.kind)
                size: 18
                color: root.entry.kind.indexOf("failed") !== -1 ? Look.danger : Look.textSecondary
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                TaosText {
                    Layout.fillWidth: true
                    text: root.entry.person
                    font.pixelSize: Look.body
                    font.weight: Font.DemiBold
                    color: Look.text
                    elide: Text.ElideRight
                }
                TaosText {
                    Layout.fillWidth: true
                    text: root.entry.kindWord
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    elide: Text.ElideRight
                }
                TaosText {
                    Layout.fillWidth: true
                    visible: root.cardTitle !== ""
                    text: root.cardTitle
                    font.pixelSize: Look.small
                    color: Look.text
                    elide: Text.ElideRight
                }
            }
            TaosText {
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: 2
                visible: root.entry.at !== undefined && root.entry.at !== ""
                text: root.entry.at !== undefined ? root.entry.at : ""
                font.pixelSize: Look.small
                color: Look.textTertiary
            }
            Glyph {
                opacity: root.opens ? 1 : 0   // keeps its room, so the times line up
                Layout.alignment: Qt.AlignVCenter
                name: "chevron-right"
                size: 14
                color: Look.textTertiary
            }
        }
    }

    // The glyph of a kind, from the kind itself (the words are translated)
    function glyphFor(kind) {
        if (kind === "project.lead_changed") return "users"
        if (kind.indexOf("failed") !== -1) return "alert"
        const group = kind.split(".")[0]
        const glyphs = { task: "check", project: "folder", member: "user", checklist: "checks", element: "file",
                         list: "list", entry: "rows" }
        return glyphs[group] !== undefined ? glyphs[group] : "history"
    }
}
