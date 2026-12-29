// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Something to know, with room for every word of it and at most one thing to do.
Rectangle {
    id: root
    property string title: ""
    property string detail: ""
    property string glyph: "info"
    property string tone: "accent"
    property string buttonText: ""
    signal pressed()

    Layout.fillWidth: true
    implicitHeight: line.implicitHeight + 2 * Look.space3
    radius: Look.heading
    color: Look.card
    Accessible.role: tone === "danger" ? Accessible.AlertMessage : Accessible.StaticText
    Accessible.name: detail !== "" ? title + ". " + detail : title

    RowLayout {
        id: line
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                  leftMargin: Look.space4; rightMargin: Look.space3 }
        spacing: Look.space3
        Glyph { name: root.glyph; size: 20; color: Look.tone(root.tone) }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            TaosText { Layout.fillWidth: true; text: root.title; wrapMode: Text.Wrap; font.weight: Font.DemiBold }
            TaosText {
                Layout.fillWidth: true
                visible: text !== ""
                text: root.detail
                wrapMode: Text.Wrap
                font.pixelSize: Look.line
                color: Look.textSecondary
            }
        }
        PillButton {
            objectName: root.objectName + "Button"
            visible: root.buttonText !== ""
            big: true
            text: root.buttonText
            onClicked: root.pressed()
        }
    }
}
