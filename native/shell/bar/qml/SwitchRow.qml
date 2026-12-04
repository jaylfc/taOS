// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A setting in a menu: a title, a short note under it, and an on/off switch on the right.
Item {
    id: r
    property string title: ""
    property string note: ""
    property bool checked: false
    property string switchName: ""
    readonly property string fontFamily: Theme.fontStack
    signal toggled(bool on)

    height: visible ? Math.max(40, texts.implicitHeight + 8) : 0
    Column {
        id: texts
        anchors.left: parent.left; anchors.right: sw.left; anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        spacing: 1
        Text { width: parent.width; text: r.title; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.text; font.family: r.fontFamily; font.pixelSize: 13; font.weight: Font.Medium }
        Text { width: parent.width; visible: r.note.length > 0; text: r.note; textFormat: Text.PlainText; wrapMode: Text.WordWrap; color: Theme.textSecondary; font.family: r.fontFamily; font.pixelSize: 11 }
    }
    MenuSwitch {
        id: sw
        objectName: r.switchName
        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
        label: r.title
        checked: r.checked
        onToggled: function (on) { r.toggled(on) }
    }
}
