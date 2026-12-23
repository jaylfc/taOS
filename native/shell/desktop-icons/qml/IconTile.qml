// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.DesktopIcons

// One desktop item: its icon (or an image's thumbnail) above a two-line label. Selected: a soft square behind the icon
// and the label on an accent plate. The label keeps a halo in the ground colour so it reads on any wallpaper.
Item {
    id: tile
    required property var desktop      // the Desktop.qml root
    required property string key
    required property string kind
    required property string name
    required property string iconSource
    required property string thumbnail
    required property string description
    required property int cellX
    required property int cellY
    required property bool selected

    readonly property bool current: desktop.desk.current === key
    readonly property bool dragging: desktop.dragging && selected
    readonly property bool dropTarget: desktop.dropKey === key
    readonly property bool editing: desktop.renaming === key
    readonly property bool keyRing: current && desktop.keyboardMode && desktop.activeFocus
    readonly property real gap: Math.round(6 * Theme.spacingFactor)

    objectName: "desktop-item:" + key
    width: Desk.cellWidth
    height: Desk.cellHeight
    x: cellX + (dragging ? desktop.dragDX : 0)
    y: cellY + (dragging ? desktop.dragDY : 0)
    z: dragging ? 10 : editing ? 5 : 0
    opacity: dragging ? 0.82 : 1
    Behavior on x { enabled: !Theme.reduceMotion && !tile.dragging; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
    Behavior on y { enabled: !Theme.reduceMotion && !tile.dragging; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }

    Accessible.role: Accessible.ListItem
    Accessible.name: name
    Accessible.description: description
    Accessible.selectable: true
    Accessible.selected: selected
    Accessible.focusable: true
    Accessible.focused: current && desktop.activeFocus
    Accessible.onPressAction: Desk.open([key])

    // the soft square behind the icon: selection, drop target, keyboard cursor
    Rectangle {
        id: plate
        anchors.horizontalCenter: parent.horizontalCenter
        y: 0
        width: Desk.iconSize + 2 * tile.gap
        height: Desk.iconSize + 2 * tile.gap
        radius: Theme.radius(10)
        color: tile.dropTarget ? Theme.selection : tile.selected ? Theme.pressed : Theme.hover
        visible: tile.selected || tile.dropTarget || hover.hovered || tile.keyRing
        opacity: tile.selected || tile.dropTarget || tile.keyRing ? 1 : 0.7
        // the focus ring only while the keyboard drives the desktop (as focus-visible on the web)
        border.width: tile.keyRing ? 2 : (tile.dropTarget ? 1 : 0)
        border.color: tile.dropTarget ? Theme.accent : Theme.focusRing
    }

    Image {
        id: art
        anchors.horizontalCenter: parent.horizontalCenter
        // a thumbnail is a 4:3 photo print (a panorama would be a sliver); an icon keeps its own shape
        readonly property bool photo: tile.thumbnail !== ""
        y: tile.gap + (photo ? Math.round(Desk.iconSize / 8) : 0)
        width: Desk.iconSize
        height: photo ? Math.round(Desk.iconSize * 0.75) : Desk.iconSize
        sourceSize: photo ? Qt.size(Desk.iconSize * 4, 0) : Qt.size(Desk.iconSize * 2, Desk.iconSize * 2)
        source: photo ? tile.thumbnail : tile.iconSource
        fillMode: photo ? Image.PreserveAspectCrop : Image.PreserveAspectFit
        clip: photo
        asynchronous: tile.thumbnail !== ""
        smooth: true
        mipmap: true
        visible: false
    }
    MultiEffect {   // a quiet shadow under the art, as on paper
        source: art
        anchors.fill: art
        shadowEnabled: Theme.shadowStrength > 0
        shadowColor: Theme.shadow
        shadowOpacity: Math.min(1, 0.32 * Theme.shadowStrength)
        shadowBlur: 0.45
        shadowVerticalOffset: 2
        autoPaddingEnabled: true
    }
    Rectangle {   // the print's border, so a dark photo does not sink into a dark wallpaper (and a light one into a light)
        visible: art.photo && art.status === Image.Ready
        anchors.fill: art
        anchors.margins: -2
        color: "transparent"
        border.width: 2
        border.color: Theme.text
        opacity: 0.9
    }

    // the label: halo for legibility, or the accent plate when selected
    Rectangle {
        id: labelPlate
        visible: !tile.editing && (tile.selected || Desk.plateLabels)
        anchors.horizontalCenter: parent.horizontalCenter
        y: label.y - 2
        width: Math.min(tile.width - 2, label.contentWidth + 12)
        height: label.contentHeight + 4
        radius: Theme.radius(5)
        color: tile.selected ? Theme.accent : Theme.glassTint
    }
    Text {
        id: label
        visible: false
        anchors.horizontalCenter: parent.horizontalCenter
        y: plate.height + Math.round(3 * Theme.spacingFactor)
        width: tile.width - 10
        text: tile.name
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        maximumLineCount: 2
        elide: Text.ElideRight
        color: tile.selected ? Theme.accentText : Theme.text
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize - 1
        font.weight: Font.Medium
        lineHeight: 1.05
    }
    MultiEffect {
        visible: !tile.editing
        source: label
        anchors.fill: label
        shadowEnabled: !tile.selected && !Desk.plateLabels
        shadowColor: Theme.ground
        shadowOpacity: 0.95
        shadowBlur: 0.35
        shadowVerticalOffset: 1
        autoPaddingEnabled: true
    }

    RenameField {
        id: renameField
        visible: tile.editing
        desktop: tile.desktop
        key: tile.key
        name: tile.name
        kind: tile.kind
        // centred under the icon, but never past the output's edge (the first column sits against it)
        x: Math.max(8 - tile.x, Math.min((tile.width - width) / 2, tile.desktop.width - 8 - width - tile.x))
        y: label.y - 2
    }

    HoverHandler { id: hover }
}
