// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Style 1.0

// One role card on the first page: a title, a subtitle, a chosen highlight.
Item {
    id: card
    signal activated()
    property string title
    property string subtitle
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
        spacing: 8
        Rectangle {
            width: 26; height: 26; radius: 13
            color: card.chosen ? TaosStyle.accent : TaosStyle.track
            Txt {
                anchors.centerIn: parent
                text: card.chosen ? "\u2713" : ""
                color: TaosStyle.accentText
                font.pixelSize: 15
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