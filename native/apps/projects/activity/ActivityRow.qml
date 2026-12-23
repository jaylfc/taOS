// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One row in the Activity tab: a day separator when the day changes, then a kind
// glyph, the person's name, the plain words, and an identifier. Rows about a card
// open that card on the board (click or Enter). Follows Look: colours, radius,
// space and type size all come from the person's theme.
C.ItemDelegate {
    id: root
    required property var model        // {day, person, kindWord, maybeId, cardId}
    required property var board        // BoardEngine: selectCard(id) opens the card
    required property bool narrow
    required property bool mid
    objectName: "activityRow"
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    Accessible.role: Accessible.ListItem
    Accessible.name: model.kindWord !== ""
        ? qsTr("%1 by %2%3").arg(model.kindWord).arg(model.person).arg(model.maybeId !== "" ? qsTr(" (%1)").arg(model.maybeId) : "")
        : qsTr("Activity for %1").arg(model.day)
    implicitHeight: narrow ? Look.minHit : 56
    padding: 0
    topPadding: 0
    bottomPadding: 0

    background: Rectangle {
        radius: Look.radiusCard - 4
        color: root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
        Behavior on color { ColorAnimation { duration: Look.fast } }
    }

    contentItem: ColumnLayout {
        spacing: Look.space1

        // Day separator: full width, shows once per day.
        TaosText {
            visible: model.day !== ""
            text: model.day
            font.pixelSize: Look.caption
            font.weight: Font.DemiBold
            color: Look.textSecondary
            Layout.leftMargin: narrow ? Look.space2 : Look.space3
            Layout.rightMargin: narrow ? Look.space2 : Look.space3
            Accessible.ignored: true
        }

        // Entry: glyph, person, kind words, plain identifier.
        RowLayout {
            visible: model.day === ""
            spacing: Look.space2
            Layout.leftMargin: narrow ? Look.space2 : Look.space3
            Layout.rightMargin: narrow ? Look.space2 : Look.space3
            Layout.topPadding: narrow ? 2 : 4
            Layout.bottomPadding: narrow ? 2 : 4

            Glyph {
                name: root.glyphForKind(model.kindWord)
                size: narrow ? 18 : 20
                stroke: 1.8
                color: Look.textSecondary
                Layout.alignment: Qt.AlignVCenter
                Accessible.ignored: true
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1

                TaosText {
                    text: model.person
                    font.pixelSize: Look.body
                    font.weight: Font.DemiBold
                    color: Look.text
                    elide: Text.ElideRight
                }
                TaosText {
                    text: model.kindWord
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    elide: Text.ElideRight
                }
                TaosText {
                    visible: model.maybeId !== ""
                    text: model.maybeId
                    font.pixelSize: Look.caption
                    color: Look.textTertiary
                    elide: Text.ElideRight
                }
            }
        }
    }

    function glyphForKind(kind) {
        if (kind.indexOf("Task") === 0) return "check";
        if (kind.indexOf("Project") === 0) return "folder";
        if (kind.indexOf("Member") === 0) return "user";
        if (kind.indexOf("Checklist") === 0) return "checks";
        if (kind.indexOf("Comment") === 0) return "message";
        if (kind.indexOf("Note") === 0) return "file";
        if (kind.indexOf("Element") === 0) return "file";
        if (kind.indexOf("List") === 0) return "list";
        if (kind.indexOf("Entry") === 0) return "rows";
        if (kind === "Project lead changed") return "users";
        if (kind.indexOf("failed") !== -1) return "alert";
        return "history";
    }

    MouseArea {
        anchors.fill: parent
        enabled: model.cardId !== "" && board !== null
        onClicked: if (model.cardId !== "" && board !== null) board.selectCard(model.cardId)
    }

    Keys.onPressed: {
        if (event.key === Qt.Key_Enter || event.key === Qt.Key_Return) {
            if (model.cardId !== "" && board !== null) {
                board.selectCard(model.cardId);
                event.accepted = true;
            }
        } else if (event.key === Qt.Key_Escape) {
            event.accepted = true;
        }
    }
}
