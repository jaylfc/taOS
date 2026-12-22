// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Style 1.0
import Taos.Apps 1.0

// One count tile on the Overview tab. It reads like a button and asks for a tab when clicked.
Rectangle {
    id: root
    objectName: "statTile-" + tileId
    property string tileId: ""
    property string label: ""
    property int value: 0
    property bool known: true
    property string glyph: "info"
    property string announce: label
    signal activated()

    radius: Look.radiusCard
    color: mouse.pressed ? Look.pressed : (mouse.containsMouse ? Look.hover : Look.card)
    border.color: Look.hairline
    border.width: 1
    implicitHeight: 92
    implicitWidth: 160
    Accessible.role: Accessible.Button
    Accessible.name: root.announce + ", " + (root.known ? root.value : qsTr("unknown"))
    Accessible.description: qsTr("Open %1").arg(root.announce)
    activeFocusOnTab: true

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Look.space4
        spacing: Look.space2
        TaosText {
            text: root.label
            color: Look.textSecondary
            font.pixelSize: Look.small
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
        TaosText {
            objectName: "stat-" + root.tileId
            text: root.known ? String(root.value) : "—"
            color: Look.text
            font.pixelSize: Look.pageTitle
            font.weight: Font.DemiBold
            Layout.fillWidth: true
            Accessible.ignored: true
        }
    }

    Glyph {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Look.space4
        name: root.glyph
        color: Look.textSecondary
        opacity: 0.7
        size: 16
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        onClicked: root.activated()
    }
    Keys.onReturnPressed: root.activated()
    Keys.onEnterPressed: root.activated()
    Keys.onSpacePressed: root.activated()

    Rectangle {
        anchors.fill: parent
        radius: root.radius
        color: "transparent"
        border.color: Look.focusRing
        border.width: 2
        visible: root.activeFocus
    }
}
