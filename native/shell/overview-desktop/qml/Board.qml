// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import QtQuick.Window
import Taos.OverviewDesktop

// The overview desktop on one output: the widget cards in balanced columns over frosted cuts of the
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
    // As many columns of at least 520 (zoomed) pixels as fit, up to five, and they share the full width:
    // 1 narrow, 2 on a laptop, 3 at 1920, 5 at 3840.
    readonly property int cols: Math.max(1, Math.min(5, Math.floor((width - 2 * margin + gutter) / (Math.round(520 * s) + gutter))))
    readonly property real colW: (width - 2 * margin - gutter * (cols - 1)) / cols
    readonly property real contentW: cols * colW + gutter * (cols - 1)

    // The wallpaper as the wallpaper layer draws it (cover the whole output, centred), shifted by what the bar
    // reserves above this surface. Drawn, so the cards' crops of it always have a rendered source; it lands
    // exactly on the wallpaper layer's own picture.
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
                    // Where this card sits on the wallpaper picture, for its frost (see GlassCard).
                    onLoaded: {
                        item.frostSource = Qt.binding(function () { return wall.source })
                        item.frostSize = Qt.binding(function () { return Qt.size(wall.width, wall.height) })
                        item.frostOrigin = Qt.binding(function () {
                            return Qt.point(flick.x + canvas.x + x - flick.contentX - wall.x, flick.y + canvas.y + y - flick.contentY - wall.y)
                        })
                    }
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
    // Masonry that keeps the columns' bottoms close: place the cards in the person's order and, separately,
    // tallest first, each time into the shortest column; keep whichever leaves the smaller gap between the
    // longest and shortest column. Inside a column the cards keep the person's order.
    function pack(order) {
        var tops = [], cols_ = []
        for (var c = 0; c < cols; c++) { tops.push(0); cols_.push([]) }
        for (var n = 0; n < order.length; n++) {
            var best = 0
            for (var k = 1; k < cols; k++) if (tops[k] < tops[best] - 1) best = k
            cols_[best].push(order[n].i)
            tops[best] += order[n].h + gutter
        }
        return { cols: cols_, spread: Math.max.apply(null, tops) - Math.min.apply(null, tops), height: Math.max.apply(null, tops) }
    }
    function relayout() {
        var items = []
        for (var i = 0; i < rep.count; i++) { var it = rep.itemAt(i); if (it) items.push({ i: i, h: it.height }) }
        if (items.length === 0) { canvas.height = 0; return }
        var inOrder = pack(items)
        var tallest = pack(items.slice().sort(function (a, b) { return b.h - a.h || a.i - b.i }))
        var p = tallest.spread + 1 < inOrder.spread ? tallest : inOrder
        // Columns left to right in the order of their first card, so the first widget stays top left.
        for (var q = 0; q < p.cols.length; q++) p.cols[q].sort(function (a, b) { return a - b })
        p.cols.sort(function (a, b) { return (a.length ? a[0] : 1e9) - (b.length ? b[0] : 1e9) })
        for (var c = 0; c < p.cols.length; c++) {
            var col = p.cols[c]
            var y = 0
            for (var j = 0; j < col.length; j++) {
                var item = rep.itemAt(col[j])
                item.x = c * (colW + gutter)
                item.y = y
                y += item.height + gutter
            }
        }
        canvas.height = Math.max(0, p.height - gutter)
    }
    onColsChanged: relayout()
    onColWChanged: relayout()
    Component.onCompleted: Wallpaper.setSize(screenSize)
}
