// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// Something the person asked for did not work, in plain words. Click to dismiss. Hidden when empty.
Rectangle {
    id: n
    property string text: ""
    readonly property string fontFamily: Theme.fontStack
    signal dismissed()

    visible: text.length > 0
    height: visible ? lbl.implicitHeight + 16 : 0
    radius: 8
    color: Theme.raised
    border.width: 1
    border.color: Theme.danger
    Accessible.role: Accessible.AlertMessage
    Accessible.name: text
    Text {
        id: lbl
        anchors.fill: parent; anchors.margins: 8
        wrapMode: Text.WordWrap
        text: n.text
        textFormat: Text.PlainText
        color: Theme.text
        font.family: n.fontFamily; font.pixelSize: 12
    }
    MouseArea { anchors.fill: parent; onClicked: n.dismissed() }
}
