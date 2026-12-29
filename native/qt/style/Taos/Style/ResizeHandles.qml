// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Templates as T

// The resize strips of a window that draws its own title bar: the compositor gives such a window no frame, so no
// edges to take hold of. All inside the window (a Wayland client gets no input outside it): 6 px along the sides and
// the bottom, only 3 px along the top, where the title bar moves the window (the same as KWin's own title bar),
// and at each corner two bars of 16 px along the edges, not a square, which would eat into the title bar buttons. Where a
// scroll bar lies under an edge strip, only the outermost 2 px resize there and the rest belongs to the scroll bar;
// the corners never give way.
Item {
    id: handles
    objectName: "resizeHandles"
    required property var window
    readonly property int edge: 6
    readonly property int topEdge: 3
    readonly property int corner: 16
    readonly property int overScrollBar: 2
    // A direction in which the window has one size only is not offered.
    readonly property int free: (window.minimumWidth < window.maximumWidth ? Qt.LeftEdge | Qt.RightEdge : 0)
                                | (window.minimumHeight < window.maximumHeight ? Qt.TopEdge | Qt.BottomEdge : 0)

    function scrollBarAt(item, x, y) {
        for (let i = 0; i < item.children.length; i++) {
            const c = item.children[i]
            if (c === handles || !c.visible)
                continue
            if (c instanceof T.ScrollBar) {
                if (c.size < 1 && c.contains(c.mapFromItem(handles, x, y)))
                    return true
            } else if (scrollBarAt(c, x, y)) {
                return true
            }
        }
        return false
    }
    function leftToScrollBar(x, y) {
        return x >= overScrollBar && y >= overScrollBar && x < width - overScrollBar && y < height - overScrollBar
            && scrollBarAt(parent, x, y)
    }

    component Strip: MouseArea {
        property int side
        readonly property int edges: side & handles.free
        readonly property bool acrossX: edges & (Qt.LeftEdge | Qt.RightEdge)
        readonly property bool acrossY: edges & (Qt.TopEdge | Qt.BottomEdge)
        readonly property bool isCorner: (side & (Qt.LeftEdge | Qt.RightEdge)) && (side & (Qt.TopEdge | Qt.BottomEdge))
        property bool yielding: false
        function yields(m) { return !isCorner && handles.leftToScrollBar(x + m.x, y + m.y) }
        visible: edges !== 0
        hoverEnabled: true
        cursorShape: yielding ? Qt.ArrowCursor
                   : acrossX && acrossY
                     ? (edges === (Qt.LeftEdge | Qt.TopEdge) || edges === (Qt.RightEdge | Qt.BottomEdge)
                        ? Qt.SizeFDiagCursor : Qt.SizeBDiagCursor)
                     : acrossX ? Qt.SizeHorCursor : Qt.SizeVerCursor
        onPositionChanged: (m) => { if (!pressed) yielding = yields(m) }
        onExited: yielding = false
        onPressed: (m) => {
            if (yields(m))
                m.accepted = false          // the scroll bar underneath takes it
            else
                handles.window.startSystemResize(edges)
        }
    }

    // edges, between the corners
    Strip { side: Qt.TopEdge; x: handles.corner; width: handles.width - 2 * handles.corner; height: handles.topEdge }
    Strip { side: Qt.BottomEdge; x: handles.corner; y: handles.height - handles.edge
            width: handles.width - 2 * handles.corner; height: handles.edge }
    Strip { side: Qt.LeftEdge; y: handles.corner; width: handles.edge; height: handles.height - 2 * handles.corner }
    Strip { side: Qt.RightEdge; x: handles.width - handles.edge; y: handles.corner
            width: handles.edge; height: handles.height - 2 * handles.corner }
    // corners: one bar along each of the two edges
    Strip { side: Qt.TopEdge | Qt.LeftEdge; width: handles.corner; height: handles.topEdge }
    Strip { side: Qt.TopEdge | Qt.LeftEdge; width: handles.topEdge; height: handles.corner }
    Strip { side: Qt.TopEdge | Qt.RightEdge; x: handles.width - handles.corner; width: handles.corner; height: handles.topEdge }
    Strip { side: Qt.TopEdge | Qt.RightEdge; x: handles.width - handles.topEdge; width: handles.topEdge; height: handles.corner }
    Strip { side: Qt.BottomEdge | Qt.LeftEdge; y: handles.height - handles.edge; width: handles.corner; height: handles.edge }
    Strip { side: Qt.BottomEdge | Qt.LeftEdge; y: handles.height - handles.corner; width: handles.edge; height: handles.corner }
    Strip { side: Qt.BottomEdge | Qt.RightEdge; x: handles.width - handles.corner; y: handles.height - handles.edge
            width: handles.corner; height: handles.edge }
    Strip { side: Qt.BottomEdge | Qt.RightEdge; x: handles.width - handles.edge; y: handles.height - handles.corner
            width: handles.edge; height: handles.corner }
}
