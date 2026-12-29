// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock
import Taos.Bar as Bar
import "qrc:/taos/bar/qml" as BarQml

Rectangle {
    id: act
    property string label: ""
    property string glyphKind: ""
    signal clicked()
    height: 52
    radius: 14
    color: actMa.containsMouse ? Theme.hover : Theme.raised
    border.width: act.activeFocus ? 2 : 1
    border.color: act.activeFocus ? Theme.focusRing : Theme.hairline
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: act.label
    Accessible.focusable: true
    Accessible.onPressAction: act.clicked()
    Keys.onReturnPressed: act.clicked()
    Keys.onEnterPressed: act.clicked()
    Keys.onSpacePressed: act.clicked()

    Column {
        anchors.centerIn: parent
        spacing: 4
        QsActionGlyph { anchors.horizontalCenter: parent.horizontalCenter; kind: act.glyphKind; color: Theme.text }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: act.label; color: Theme.text
            font.family: Theme.fontStack; font.pixelSize: 10; font.weight: Font.Medium
        }
    }
    MouseArea { id: actMa; anchors.fill: parent; hoverEnabled: true; onClicked: act.clicked() }
}
