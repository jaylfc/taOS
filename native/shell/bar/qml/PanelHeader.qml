// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Bar

// The top line of a panel page: a round back button (when there is somewhere to go back to), the page's name, and the
// page's own switch.
Item {
    id: h
    property string title: ""
    property bool showBack: false
    property string backName: qsTr("Back")
    property bool switchShown: false
    property bool switchEnabled: true
    property bool switchOn: false
    property string switchName: title
    property string switchId: ""
    signal back()
    signal toggled(bool on)

    width: parent ? parent.width : 360
    height: 36

    Rectangle {
        id: backBtn
        objectName: "panelBack"
        visible: h.showBack
        width: h.showBack ? 34 : 0; height: 34
        radius: height / 2
        anchors.verticalCenter: parent.verticalCenter
        color: tap.pressed ? Theme.pressed : tap.containsMouse ? Theme.hover : Theme.track
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: h.backName
        Accessible.focusable: true
        Accessible.onPressAction: h.back()
        Keys.onReturnPressed: h.back()
        Keys.onEnterPressed: h.back()
        Keys.onSpacePressed: h.back()
        Shape {
            anchors.centerIn: parent
            width: 8; height: 12
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: Theme.text; strokeWidth: Theme.iconStroke; fillColor: "transparent"
                capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                startX: 7; startY: 1
                PathLine { x: 1.5; y: 6 }
                PathLine { x: 7; y: 11 }
            }
        }
        Rectangle {
            anchors.fill: parent; anchors.margins: -2
            radius: height / 2
            color: "transparent"
            border.width: 2; border.color: Theme.focusRing
            visible: backBtn.activeFocus
        }
        MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; onClicked: h.back() }
    }
    Text {
        anchors.left: parent.left; anchors.leftMargin: h.showBack ? 45 : 4
        anchors.right: sw.visible ? sw.left : parent.right; anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        text: h.title
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: Theme.text
        font.family: Theme.fontStack; font.pixelSize: Theme.fontSize + 3; font.weight: Font.Bold
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }
    MenuSwitch {
        id: sw
        objectName: h.switchId
        visible: h.switchShown
        enabled: h.switchEnabled
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        label: h.switchName
        checked: h.switchOn
        onToggled: function (on) { h.toggled(on) }
    }
}
