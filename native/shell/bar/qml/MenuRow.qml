// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// One rounded tile of a panel: a round icon, a name and a state, and at the far end a tick when it is the chosen one.
// An optional small action (Forget, Disconnect, Pair) shows on hover or focus. Enter or Space activates; Delete runs
// the action. Children go into the round icon (give them `color: row.glyphColor`); `trailing` sits before the tick.
// `plain` is the slim row of a menu (the taOS menu): one line or two, no tile, no icon and no tick.
Item {
    id: row
    property string title: ""
    property string subtitle: ""
    property string accessibleName: title
    property string accessibleHint: ""
    property bool emphasized: false      // the chosen one: accent tint, filled icon and a tick
    property bool ticked: true           // false where something else at the far end says it (a switch)
    property bool chevron: false         // the row leads to another page
    property bool wrapSubtitle: false
    property string actionText: ""
    property string actionName: actionText
    property bool actionAlways: false
    property bool interactive: true
    property bool focusable: interactive
    property bool plain: false
    readonly property real corner: Theme.radius(plain ? 8 : 16)
    default property alias leading: leadSlot.data
    property alias trailing: trailSlot.data
    readonly property color glyphColor: emphasized ? Theme.accentText : Theme.text
    readonly property string fontFamily: Theme.fontStack
    signal activated()
    signal actionTriggered()

    width: parent ? parent.width : 360
    height: plain ? 36 : Math.max(subtitle.length > 0 ? 54 : 46, texts.implicitHeight + 16)
    activeFocusOnTab: focusable

    Accessible.role: interactive ? Accessible.Button : Accessible.StaticText
    Accessible.name: accessibleName
    Accessible.description: accessibleHint
    Accessible.focusable: focusable
    Accessible.onPressAction: if (interactive) row.activated()

    HoverHandler { id: hover; enabled: row.interactive }
    Rectangle {
        anchors.fill: parent
        radius: row.corner
        color: Theme.track
        visible: !row.plain
    }
    Rectangle {
        anchors.fill: parent
        radius: row.corner
        color: row.emphasized && !row.plain ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.22) : "transparent"
    }
    Rectangle {
        anchors.fill: parent
        radius: row.corner
        color: !row.interactive ? "transparent" : tap.pressed ? Theme.pressed : (hover.hovered || row.activeFocus) ? Theme.hover : "transparent"
        Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 100 } }
    }
    Rectangle {
        anchors.fill: parent
        radius: row.corner
        color: "transparent"
        border.width: 2
        border.color: Theme.focusRing
        visible: row.activeFocus
    }
    MouseArea {
        id: tap
        anchors.fill: parent
        enabled: row.interactive
        onClicked: row.activated()
    }
    Rectangle {
        id: circle
        objectName: "rowIcon"
        visible: !row.plain
        x: 12
        anchors.verticalCenter: parent.verticalCenter
        width: 34; height: 34; radius: 17
        color: row.emphasized ? Theme.accent : Theme.hover
        Item { id: leadSlot; anchors.fill: parent }
    }
    Column {
        id: texts
        anchors.left: parent.left
        anchors.leftMargin: row.plain ? 12 : 58
        anchors.right: trailRow.left
        anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        spacing: 1
        Text {
            width: parent.width
            text: row.title
            textFormat: Text.PlainText  // network and device names are chosen by others
            elide: Text.ElideRight
            color: Theme.text
            font.family: row.fontFamily
            font.pixelSize: row.plain ? 12 : Theme.fontSize + 1
            font.weight: (row.plain ? row.emphasized : row.subtitle.length > 0) ? Font.DemiBold : Font.Medium
        }
        Text {
            visible: row.subtitle.length > 0
            width: parent.width
            text: row.subtitle
            textFormat: Text.PlainText
            elide: Text.ElideRight
            wrapMode: row.wrapSubtitle ? Text.WordWrap : Text.NoWrap
            color: Theme.textSecondary
            font.family: row.fontFamily
            font.pixelSize: row.plain ? 11 : Theme.fontSize - 1
            font.features: { "tnum": 1 }
        }
    }
    Row {
        id: trailRow
        anchors.right: parent.right
        anchors.rightMargin: row.plain ? 10 : 12
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
        Rectangle {
            id: actionBtn
            visible: row.actionText.length > 0 && (row.actionAlways || hover.hovered || row.activeFocus)
            anchors.verticalCenter: parent.verticalCenter
            width: actionLabel.implicitWidth + 26
            height: 30
            radius: 15
            color: actionTap.pressed || actionTap.containsMouse ? Theme.pressed : Theme.hover
            Accessible.role: Accessible.Button
            Accessible.name: row.actionName
            Accessible.onPressAction: row.actionTriggered()
            Text {
                id: actionLabel
                anchors.centerIn: parent
                text: row.actionText
                color: Theme.text
                font.family: row.fontFamily
                font.pixelSize: Theme.fontSize
                font.weight: Font.DemiBold
            }
            MouseArea {
                id: actionTap
                anchors.fill: parent
                hoverEnabled: true
                onClicked: row.actionTriggered()
            }
        }
        Item {
            id: trailSlot
            anchors.verticalCenter: parent.verticalCenter
            width: childrenRect.width
            height: childrenRect.height
        }
        CheckGlyph {
            objectName: "rowTick"
            visible: row.emphasized && row.ticked && !row.plain
            anchors.verticalCenter: parent.verticalCenter
            color: Theme.accent
        }
        Text {
            visible: row.chevron
            anchors.verticalCenter: parent.verticalCenter
            text: "\u203a"
            color: Theme.textSecondary
            font.family: row.fontFamily
            font.pixelSize: Theme.fontSize + 5
            Accessible.ignored: true
        }
    }
    Keys.onReturnPressed: if (interactive) row.activated()
    Keys.onEnterPressed: if (interactive) row.activated()
    Keys.onSpacePressed: if (interactive) row.activated()
    Keys.onDeletePressed: if (actionText.length > 0) row.actionTriggered()
}
