// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Dock

// One panel of the dock menu: the glass, the rows, and (for a row with children) the next panel, to its side. The state
// of the whole menu (which row of which level has the cursor) lives in the overlay, `menu.cur`, so the keyboard and the
// pointer drive the same thing.
Item {
    id: panel
    objectName: "glassPanel"
    property real radius: 12
    property var menu: null             // the DockMenu overlay
    property var rows: []               // this level's rows
    property var path: []               // the indices that lead here: [] for the first panel, [3] for the children of row 3
    readonly property int level: path.length
    property real placeAbsX: 0
    property real placeAbsY: 0
    width: level === 0 ? 290 : 232
    height: col.implicitHeight + 12
    readonly property bool dark: menu ? menu.dark : (Theme.variant !== "light")
    readonly property bool blurred: Theme.compositorBlur && Theme.dockSurface === "translucent"

    // MultiEffect draws its source as well. With real blur that opaque copy would hide the glass, so the mask cuts the
    // panel out and only the shadow around it stays. The source has its own margin: source and mask are the same picture.
    Item {
        id: shadowSource
        anchors.fill: parent
        anchors.margins: -48
        visible: false
        layer.enabled: true
        Rectangle { anchors.fill: parent; anchors.margins: 48; radius: panel.radius; color: Theme.ground }
    }
    MultiEffect {
        anchors.fill: shadowSource
        source: shadowSource
        autoPaddingEnabled: false
        shadowEnabled: Theme.shadowStrength > 0
        shadowColor: Theme.shadow
        shadowOpacity: Math.min(1, (panel.dark ? 0.45 : 0.28) * Theme.shadowStrength)
        shadowBlur: 1.0
        shadowVerticalOffset: 8
        maskEnabled: panel.blurred
        maskSource: shadowSource
        maskInverted: true
        maskThresholdMin: 0.5
        maskSpreadAtMin: 1.0
    }
    Rectangle {
        anchors.fill: parent
        radius: panel.radius
        color: panel.blurred ? "transparent"
             : Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, panel.dark ? 0.90 : 0.94)
        gradient: panel.blurred ? dockMenuBlurGrad : null
        Gradient {
            id: dockMenuBlurGrad
            GradientStop { position: 0.0; color: Theme.glassBlurTop }
            GradientStop { position: 1.0; color: Theme.glassBlurBottom }
        }
        border.width: panel.blurred ? 0 : 1
        border.color: Theme.glassStroke
    }
    Canvas {
        visible: panel.blurred && Theme.borderWidth > 0
        anchors.fill: parent
        antialiasing: true
        readonly property color topC: Theme.glassRimTop
        readonly property color botC: Theme.glassRimBottom
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onTopCChanged: requestPaint()
        onBotCChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d");
            ctx.clearRect(0, 0, width, height);
            if (width <= 1 || height <= 1) return;
            var x = 0.5, y = 0.5, w = width - 1, h = height - 1;
            var r = Math.max(0, Math.min(panel.radius, Math.min(w, h) / 2));
            ctx.beginPath();
            ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.arcTo(x + w, y, x + w, y + r, r);
            ctx.lineTo(x + w, y + h - r); ctx.arcTo(x + w, y + h, x + w - r, y + h, r);
            ctx.lineTo(x + r, y + h); ctx.arcTo(x, y + h, x, y + h - r, r);
            ctx.lineTo(x, y + r); ctx.arcTo(x, y, x + r, y, r);
            ctx.closePath();
            var grad = ctx.createLinearGradient(0, 0, 0, height);
            grad.addColorStop(0.0, topC);
            grad.addColorStop(1.0, botC);
            ctx.lineWidth = 1;
            ctx.strokeStyle = grad;
            ctx.stroke();
        }
    }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; Accessible.ignored: true }

    Column {
        id: col
        x: 6
        y: 6
        width: parent.width - 12
        spacing: 2
        Repeater {
            model: panel.rows
            delegate: Item {
                id: row
                required property int index
                required property var modelData
                readonly property bool hasChildren: !!modelData.children && modelData.children.length > 0
                readonly property bool open: hasChildren && panel.menu.cur.length > panel.level + 1 && panel.menu.cur[panel.level] === index
                readonly property bool onCursor: panel.menu.cur.length > panel.level && panel.menu.cur[panel.level] === index
                readonly property bool active: onCursor && panel.menu.cur.length === panel.level + 1      // the keyboard is on this row
                width: col.width
                height: modelData.separator ? 9 : 32
                Rectangle {
                    visible: row.modelData.separator
                    anchors.verticalCenter: parent.verticalCenter
                    x: 8
                    width: parent.width - 16
                    height: 1
                    color: Theme.hairline
                }
                Rectangle {
                    visible: !row.modelData.separator
                    anchors.fill: parent
                    radius: 8
                    color: ma.pressed ? Theme.pressed : (ma.containsMouse || row.onCursor) ? Theme.hover : "transparent"
                    border.width: row.active ? 1 : 0
                    border.color: Theme.focusRing
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 10
                        width: parent.width - 20 - (row.hasChildren || row.modelData.current ? 20 : 0)
                        elide: Text.ElideRight
                        text: row.modelData.text + (row.modelData.minimised ? "  (minimised)" : "")
                        color: row.modelData.current && !row.modelData.checkable ? Theme.textSecondary : !row.modelData.enabled ? Theme.textTertiary : row.modelData.danger ? Theme.danger : Theme.text
                        font.family: panel.menu.fontFamily
                        font.pixelSize: 13
                    }
                    MenuGlyph {
                        visible: row.hasChildren || row.modelData.current
                        anchors.right: parent.right
                        anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        kind: row.hasChildren ? "chevron" : "check"
                        color: row.modelData.current && !row.modelData.checkable ? Theme.textSecondary : Theme.text
                    }
                    MouseArea {
                        id: ma
                        anchors.fill: parent
                        hoverEnabled: true
                        enabled: row.modelData.enabled || row.hasChildren
                        onEntered: panel.menu.hover(panel.level, row.index, row.hasChildren)
                        onClicked: { if (row.modelData.opens) panel.menu.open(panel.level, row.index); else Dock.invokePath(panel.path.concat([row.index])) }
                        Accessible.role: Accessible.MenuItem
                        Accessible.name: row.modelData.accessible ? row.modelData.accessible : row.modelData.text
                        Accessible.checkable: !!row.modelData.checkable
                        Accessible.checked: !!row.modelData.checkable && row.modelData.current
                        Accessible.description: row.hasChildren ? qsTr("Opens a submenu") : ""
                        Accessible.onPressAction: { if (row.modelData.opens) panel.menu.open(panel.level, row.index); else Dock.invokePath(panel.path.concat([row.index])) }
                    }
                }
                // the next panel, beside this row; flipped to the other side when it would leave the output
                Loader {
                    id: sub
                    active: row.open
                    source: "MenuPanel.qml"      // by name: a component cannot instantiate its own type directly
                    onLoaded: {
                        var c = item
                        c.menu = panel.menu
                        c.rows = Qt.binding(() => row.modelData.children)
                        c.path = Qt.binding(() => panel.path.concat([row.index]))
                        var rowAbsX = () => panel.placeAbsX + col.x
                        var rowAbsY = () => panel.placeAbsY + col.y + row.y
                        var flip = () => panel.placeAbsX + panel.width + 4 + c.width + 8 > panel.menu.width
                        c.x = Qt.binding(() => flip() ? -c.width - 10 : panel.width - 2)
                        c.y = Qt.binding(() => Math.max(8 - rowAbsY(), Math.min(-6, panel.menu.height - 8 - c.height - rowAbsY())))
                        c.placeAbsX = Qt.binding(() => rowAbsX() + c.x)
                        c.placeAbsY = Qt.binding(() => rowAbsY() + c.y)
                    }
                }
            }
        }
    }
}
