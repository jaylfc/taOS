// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A card that leads with a picture: a 16:9 cover, a title, one line of facts and an optional two-line summary.
// `badge` sits on the cover on a veil of the window colour, so it reads on any picture in any theme. With
// `problem` set the card shows that instead of a cover (a thing that could not be read) and does nothing on click.
C.AbstractButton {
    id: root
    property url cover: ""
    property string title: ""
    property string meta: ""
    property string summary: ""
    property string badge: ""
    property string problem: ""
    property bool selected: false
    implicitWidth: 300
    implicitHeight: art.height + body.implicitHeight + Look.space3 * 2
    hoverEnabled: problem === ""
    enabled: problem === ""
    focusPolicy: problem === "" ? Qt.StrongFocus : Qt.NoFocus
    Accessible.role: problem === "" ? Accessible.Button : Accessible.StaticText
    Accessible.name: title + (meta !== "" ? ", " + meta : "") + (problem !== "" ? ". " + problem : "")
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    background: Rectangle {
        radius: Look.radiusCard
        color: root.down ? Look.raised : Look.card
        border.width: root.visualFocus || root.selected ? 2 : 1
        border.color: root.visualFocus ? Look.focusRing : root.selected ? Look.accent : root.hovered ? Look.glassStroke : Look.hairline
        Behavior on border.color { ColorAnimation { duration: Look.fast; easing.type: Look.ease } }
    }
    contentItem: Item {
        CoverArt {
            id: art
            visible: root.problem === ""
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 1 }
            height: Math.round(width * 9 / 16)
            radius: Look.radiusCard - 1
            source: root.cover
            name: root.title
            backdrop: Look.ground
        }
        Rectangle {
            visible: root.problem !== ""
            anchors.fill: art
            radius: Look.radiusCard - 1
            color: Look.tint(Look.danger, 0.08)
            Glyph { anchors.centerIn: parent; name: "alert"; size: 28; stroke: 1.6; color: Look.danger }
        }
        Rectangle {
            visible: root.badge !== "" && root.problem === ""
            anchors { left: art.left; top: art.top; margins: Look.space2 }
            height: 22
            width: badgeText.implicitWidth + Look.space4
            radius: height / 2
            color: Look.veil(0.78)
            TaosText { id: badgeText; anchors.centerIn: parent; text: root.badge; font.pixelSize: Look.caption; font.weight: Font.DemiBold }
        }
        ColumnLayout {
            id: body
            anchors { left: parent.left; right: parent.right; top: art.bottom; margins: Look.space3 }
            spacing: 2
            TaosText { text: root.title; Layout.fillWidth: true; elide: Text.ElideRight
                       font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold }
            TaosText { visible: root.meta !== ""; text: root.meta; Layout.fillWidth: true; elide: Text.ElideRight
                       font.pixelSize: Look.small; color: Look.textSecondary }
            TaosText { visible: root.summary !== "" && root.problem === ""; text: root.summary; Layout.fillWidth: true
                       Layout.topMargin: Look.space1; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                       lineHeight: 1.25; color: Look.textSecondary }
            TaosText { visible: root.problem !== ""; text: root.problem; Layout.fillWidth: true; Layout.topMargin: Look.space1
                       wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; color: Look.danger }
        }
    }
    HoverHandler { enabled: root.problem === ""; cursorShape: Qt.PointingHandCursor }
}
