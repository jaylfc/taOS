// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Style 1.0

// One graphics card: its name, its memory and how much is in use now. `selectable` turns it into a choice
// (a check in the corner, the accent outline when chosen); `toggled()` fires when the person flips it.
// `unavailableText` (for an app in an app group: a card this computer cannot hand to it) dims the tile, says why and
// takes it out of the choice.
C.AbstractButton {
    id: tile
    property var card: ({})
    property bool selectable: false
    property bool chosen: false
    property string unavailableText: ""
    readonly property bool choosable: selectable && unavailableText.length === 0
    signal flipped()

    implicitHeight: col.implicitHeight + 28
    focusPolicy: choosable ? Qt.StrongFocus : Qt.NoFocus
    hoverEnabled: choosable
    checkable: false
    Accessible.role: selectable ? Accessible.CheckBox : Accessible.StaticText
    Accessible.name: (card.label || "") + ", " + (unavailableText.length ? unavailableText : (card.memoryLine || ""))
    Accessible.checked: chosen
    onClicked: if (choosable) flipped()
    Keys.onSpacePressed: if (choosable) flipped()

    background: Rectangle {
        radius: TaosStyle.radius - 4
        color: tile.choosable && tile.down ? TaosStyle.selection
             : tile.choosable && tile.hovered ? TaosStyle.raised : TaosStyle.surface
        border.width: tile.visualFocus || (tile.selectable && tile.chosen) ? 2 : 1
        border.color: tile.visualFocus ? TaosStyle.focusRing
                    : (tile.selectable && tile.chosen) ? TaosStyle.accent : TaosStyle.hairline
        Behavior on color { ColorAnimation { duration: TaosStyle.reduceMotion ? 0 : 150 } }
    }
    contentItem: Item {}

    ColumnLayout {
        id: col
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Icon { name: "gpu"; size: 20; color: tile.chosen && tile.choosable ? TaosStyle.accent : tile.unavailableText.length ? TaosStyle.textTertiary : TaosStyle.textSecondary }
            Txt {
                Layout.fillWidth: true
                text: tile.card.label || ""
                font.weight: Font.DemiBold
                color: tile.unavailableText.length ? TaosStyle.textSecondary : TaosStyle.text
                elide: Text.ElideRight
                wrapMode: Text.NoWrap
                Accessible.ignored: true
            }
            Rectangle {
                visible: tile.choosable
                width: 20; height: 20; radius: 10
                color: tile.chosen ? TaosStyle.accent : "transparent"
                border.width: tile.chosen ? 0 : 1.5
                border.color: TaosStyle.textTertiary
                Icon { anchors.centerIn: parent; visible: tile.chosen; name: "check"; size: 14; color: TaosStyle.accentText }
            }
        }
        // memory in use: the track always shows; the fill only when the reading is known (never a fake zero)
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 6
            radius: 3
            color: TaosStyle.track
            Rectangle {
                visible: (tile.card.usedFraction ?? -1) >= 0
                width: parent.width * Math.max(0, tile.card.usedFraction ?? 0)
                height: parent.height
                radius: 3
                color: TaosStyle.accent
                Behavior on width { NumberAnimation { duration: TaosStyle.reduceMotion ? 0 : 200; easing.type: Easing.OutCubic } }
            }
        }
        Txt {
            Layout.fillWidth: true
            text: tile.unavailableText.length ? tile.unavailableText
                : tile.card.connected === false ? qsTr("Not connected") : (tile.card.memoryLine || "")
            font.pixelSize: TaosStyle.smallSize
            color: tile.card.connected === false && !tile.unavailableText.length ? TaosStyle.warning : TaosStyle.textSecondary
            Accessible.ignored: true
        }
    }
}
