// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Style 1.0

// One role card on the first page: an icon mark, a title, a subtitle, a
// chosen highlight. The mark replaces the old empty grey circle (msg 10125
// item 1): the canvas-drawn "new taOS" and "join" marks.
Item {
    id: card
    signal activated()
    property string title
    property string subtitle
    property string mark: ""      // "new" | "join"
    property bool chosen

    Rectangle {
        anchors.fill: parent
        radius: 14
        color: card.chosen ? TaosStyle.selection : TaosStyle.surface
        border.width: card.chosen ? 2 : 1
        border.color: card.chosen ? TaosStyle.accent : TaosStyle.hairline
        Behavior on color { ColorAnimation { duration: TaosStyle.reduceMotion ? 0 : 150 } }
    }
    ColumnLayout {
        anchors { fill: parent; margins: 18 }
        spacing: 10
        // The mark tile: a quiet rounded square holding the drawn mark.
        Rectangle {
            width: 44; height: 44; radius: 12
            color: card.chosen ? TaosStyle.raised : TaosStyle.track
            border.width: 1
            border.color: card.chosen ? TaosStyle.accent : "transparent"
            NewTaosMark {
                visible: card.mark === "new"
                anchors.centerIn: parent
                width: 26; height: 26
                color: card.chosen ? TaosStyle.text : TaosStyle.textSecondary
            }
            JoinMark {
                visible: card.mark === "join"
                anchors.centerIn: parent
                width: 26; height: 26
                color: card.chosen ? TaosStyle.text : TaosStyle.textSecondary
            }
        }
        Txt {
            Layout.fillWidth: true
            text: card.title
            font.pixelSize: TaosStyle.bodySize
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
        }
        Txt {
            Layout.fillWidth: true
            text: card.subtitle
            color: TaosStyle.textSecondary
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }
        Item { Layout.fillHeight: true }
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: card.activated()
    }
    Accessible.role: Accessible.Button
    Accessible.name: card.title
}