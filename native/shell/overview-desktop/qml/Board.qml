// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import QtQuick.Window
import Taos.OverviewDesktop

// The overview desktop on one output: the widget cards in balanced columns over a blurred copy of the
// wallpaper. Column count follows the usable width (1 on narrow, up to 5 on ultrawide); the content is
// centred and a card never grows past a readable width. Reading and Tab order follow the widget order.
Item {
    id: board
    property string outputName: ""
    // The whole output (the surface is smaller by what the bar reserves); the offscreen renderer sets it.
    property size screenSize: Qt.size(Screen.width, Screen.height)
    objectName: "overviewDesktop"
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Overview desktop")
    Accessible.description: qsTr("Widgets about this computer, your agents and the cluster. Meta+Alt+O switches back to icons.")

    readonly property real zoom: Math.max(1, Math.min(1.25, Math.min(width / 2560, height / 880)))
    readonly property real s: Style.spacingFactor * zoom
    readonly property int margin: Math.round(32 * s)
    readonly property int gutter: Math.round(20 * s)
    // The dock floats over the bottom edge (it reserves no space): keep the cards clear of it.
    readonly property int bottomClear: Style.dockMode === "taskbar" ? Style.taskbarHeight + margin : Math.round(88 * s)
    // Columns by the width at the board's zoom: 1 narrow, 2 laptop, 3 at 1920, 4 on ultrawide, 5 on very wide.
    readonly property real zw: width / zoom
    readonly property int cols: zw < 1100 ? 1 : zw < 1800 ? 2 : zw < 2600 ? 3 : zw < 3300 ? 4 : 5
    readonly property real colW: Math.min(Math.round(600 * s), (width - 2 * margin - gutter * (cols - 1)) / cols)
    readonly property real contentW: cols * colW + gutter * (cols - 1)

    // The wallpaper as the wallpaper layer draws it (cover the whole output, centred), shifted by what the bar
    // reserves above this surface, then blurred: the cards cut their frosted glass out of it.
    // Drawn (not hidden) so the blur has a live source: it lands exactly on the wallpaper layer's own picture.
    Image {
        id: wall
        source: Wallpaper.source
        asynchronous: true
        fillMode: Image.PreserveAspectCrop
        width: board.screenSize.width
        height: board.screenSize.height
        x: 0
        y: Theme.barEdge === "bottom" ? 0 : board.height - board.screenSize.height
        sourceSize: board.screenSize
    }
    // The blurred copy must be a rendered item (a hidden effect is never drawn, so the cards' crops would be
    // empty): it lives in a zero-size clipping box, drawn into the cards' textures but never on screen.
    Item {
        width: 0; height: 0
        clip: true
        MultiEffect {
            id: blurred
            x: wall.x; y: wall.y; width: wall.width; height: wall.height
            source: wall
            blurEnabled: true
            blur: 1.0
            blurMax: 64
            blurMultiplier: 1.5
            saturation: 0.1
            brightness: Style.dark ? -0.06 : 0.04
        }
    }
    readonly property Item backdrop: wall.status === Image.Ready ? blurred : null

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.bottomMargin: board.bottomClear - board.margin
        contentWidth: width
        contentHeight: canvas.height + 2 * board.margin
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        interactive: contentHeight > height

        Item {
            id: canvas
            x: (board.width - board.contentW) / 2
            y: board.margin
            width: board.contentW
            height: 0

            opacity: 0
            transform: Translate { id: lift; y: Style.reduceMotion ? 0 : Math.round(12 * board.s) }
            Component.onCompleted: appear.start()
            ParallelAnimation {
                id: appear
                NumberAnimation { target: canvas; property: "opacity"; to: 1; duration: Style.reduceMotion ? 0 : 180; easing.type: Easing.OutCubic }
                NumberAnimation { target: lift; property: "y"; to: 0; duration: Style.reduceMotion ? 0 : 180; easing.type: Easing.OutCubic }
            }

            Repeater {
                id: rep
                model: Widgets.visible
                delegate: Loader {
                    required property string modelData
                    required property int index
                    width: board.colW
                    height: item ? item.implicitHeight : 0
                    source: "Widget" + modelData.charAt(0).toUpperCase() + modelData.slice(1) + ".qml"
                    onLoaded: item.backdrop = Qt.binding(function () { return board.backdrop })
                    onHeightChanged: board.relayout()
                    Behavior on x { enabled: !Style.reduceMotion; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
                    Behavior on y { enabled: !Style.reduceMotion; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
                }
                onItemAdded: board.relayout()
                onItemRemoved: board.relayout()
            }
        }
    }

    // Balanced columns: each card, in order, goes to the shortest column.
    function relayout() {
        var tops = []
        for (var c = 0; c < cols; c++) tops.push(0)
        for (var i = 0; i < rep.count; i++) {
            var it = rep.itemAt(i)
            if (!it) continue
            var best = 0
            for (var k = 1; k < cols; k++) if (tops[k] < tops[best] - 1) best = k
            it.x = best * (colW + gutter)
            it.y = tops[best]
            tops[best] += it.height + gutter
        }
        var h = 0
        for (var j = 0; j < cols; j++) h = Math.max(h, tops[j])
        canvas.height = Math.max(0, h - gutter)
    }
    onColsChanged: relayout()
    onColWChanged: relayout()
    Component.onCompleted: Wallpaper.setSize(screenSize)
}
