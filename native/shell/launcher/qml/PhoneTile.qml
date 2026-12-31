// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// One app on the phone's home page (icon with its name under it) or in its dock (the icon alone). An app that runs on
// another machine says so in a small line at the bottom; that line never moves the icon, and a local app has none.
Item {
    id: t
    property string appId: ""
    property string name: ""
    property string icon: ""
    property bool hasIcon: false
    property string locationLabel: ""
    property string locationKind: ""
    property bool selected: false
    property bool showName: true
    property real iconSize: Style.space(60)
    readonly property real labelRoom: height - Style.space(2) - (showName ? title.y + title.height : art.y + art.height)
    signal activated()
    signal contextRequested()
    signal hovered()

    Accessible.role: Accessible.Button
    Accessible.name: locationLabel.length > 0 ? qsTr("%1, %2").arg(name).arg(locationLabel) : name
    Accessible.focusable: true
    Accessible.onPressAction: t.activated()

    Rectangle {
        anchors.fill: parent
        anchors.margins: Style.space(2)
        radius: Style.radius(14)
        color: t.selected ? Style.raised : area.lit ? Style.surface : "transparent"
        border.width: t.selected ? Math.max(1, Style.borderWidth) : 0
        border.color: Style.focusRing
        Behavior on color { ColorAnimation { duration: Style.reduceMotion ? 0 : 120 } }
    }
    AppIcon {
        id: art
        anchors.horizontalCenter: parent.horizontalCenter
        y: t.showName ? Style.space(10) : Math.round((t.height - height) / 2)
        size: t.iconSize; source: t.icon; hasIcon: t.hasIcon; name: t.name
    }
    Text {
        id: title
        visible: t.showName
        y: art.y + art.height + Style.space(6)
        x: Style.space(4)
        width: parent.width - 2 * x
        horizontalAlignment: Text.AlignHCenter
        text: t.name
        color: Style.text
        elide: Text.ElideRight
        maximumLineCount: 1
        font.family: Style.fontStack
        font.pixelSize: Style.fontSize
        font.weight: Font.Medium
    }
    Text {
        visible: t.locationLabel.length > 0
        y: t.height - Style.space(2) - t.labelRoom
        x: Style.space(4)
        width: parent.width - 2 * x
        height: t.labelRoom
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        text: t.locationLabel
        color: Style.text
        elide: Text.ElideRight
        maximumLineCount: 1
        font.family: Style.fontStack
        font.pixelSize: Math.max(10, Style.fontSize - 3)
    }
    HoverArea {
        id: area
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onPointAt: t.hovered()
        onClicked: (m) => { if (m.button === Qt.RightButton) t.contextRequested(); else t.activated(); }
        onPressAndHold: t.contextRequested()
        Accessible.ignored: true
    }
}
