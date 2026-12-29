// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The window of a bar menu: a clear layer surface over the whole output (the
// click that dismisses the menu lands on it) and the frosted panel under the
// icon, with the same open and close motion as the network menu. Children go
// into the panel's column. Escape closes; Up and Down move between rows.
FocusScope {
    id: root
    property int barHeight: 40
    property string barEdge: "top"          // the edge the bar or taskbar sits on: the panel opens away from it
    readonly property bool atBottom: barEdge === "bottom"
    property bool anchorLeft: false
    property real anchorX: 8
    property real anchorRight: width - 16
    property string title: ""
    // A phone-width screen: the panel spans it, 8 px from each edge.
    property int panelWidth: width > 0 && width < 480 ? width - 16 : 392
    property bool closing: false
    property int padding: 16                // between the glass and what is in it
    property int rowSpacing: 8
    property real panelRadius: Math.round(28 * Theme.radiusScale)
    // false: Escape and a click outside do not close the menu; they emit dismissAttempt instead
    // (the display menu uses that to say "go back to the old mode" while it asks to keep a change).
    property bool dismissible: true
    property string typeQuery: ""
    signal dismissAttempt()
    default property alias content: col.data
    readonly property string fontFamily: Theme.fontStack

    focus: true
    Accessible.role: Accessible.Pane
    Accessible.name: title

    Timer {
        id: typeResetTimer
        interval: 900
        onTriggered: root.typeQuery = ""
    }

    function findRowByQuery(q) {
        var needle = q.toLowerCase()
        var firstContains = null
        function walk(item) {
            if (!item || !item.visible) return null
            if (item.interactive === true && typeof item.title === "string" && item.title.length > 0) {
                var t = item.title.toLowerCase()
                if (t.indexOf(needle) === 0) return item
                if (!firstContains && t.indexOf(needle) >= 0) firstContains = item
            }
            var kids = item.children || []
            for (var i = 0; i < kids.length; ++i) {
                var found = walk(kids[i])
                if (found) return found
            }
            return null
        }
        return walk(col) || firstContains
    }

    function beginClose() {
        if (closing) return
        if (!dismissible) { dismissAttempt(); return }
        closing = true
        if (Theme.reduceMotion) MenuHost.finishClose()
        else closeAnim.start()
    }
    function moveFocus(forward) {
        var cur = root.Window.window ? root.Window.window.activeFocusItem : null
        var n = cur ? cur.nextItemInFocusChain(forward) : null
        if (n) n.forceActiveFocus()
    }
    Keys.onEscapePressed: beginClose()
    Keys.onDownPressed: moveFocus(true)
    Keys.onUpPressed: moveFocus(false)
    Keys.onPressed: function(event) {
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
            return
        if (event.text && event.text.length === 1 && event.key !== Qt.Key_Space && event.key !== Qt.Key_Return && event.key !== Qt.Key_Enter && event.key !== Qt.Key_Escape && event.key !== Qt.Key_Tab) {
            root.typeQuery += event.text
            typeResetTimer.restart()
            var target = root.findRowByQuery(root.typeQuery)
            if (target) {
                target.forceActiveFocus()
                event.accepted = true
            }
        }
    }
    Component.onCompleted: {
        root.forceActiveFocus()
        if (!Theme.reduceMotion) openAnim.start(); else panel.opacity = 1
    }

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: root.beginClose()
        Accessible.ignored: true
    }
    Item {
        id: panel
        width: root.panelWidth
        x: root.anchorLeft
           ? Math.max(8, Math.min(root.width - width - 8, root.anchorX))
           : Math.max(8, Math.min(root.width - width - 8, root.anchorRight - width))
        readonly property real restY: root.atBottom ? root.height - root.barHeight - 6 - height : root.barHeight + 6
        y: restY
        height: Math.min(flick.contentHeight + 2 * root.padding, root.height - root.barHeight - 18)
        opacity: 0
        transformOrigin: root.anchorLeft
                         ? (root.atBottom ? Item.BottomLeft : Item.TopLeft)
                         : (root.atBottom ? Item.BottomRight : Item.TopRight)
        Accessible.role: Accessible.Pane
        Accessible.name: root.title

        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
        MenuPanel { anchors.fill: parent; radius: root.panelRadius }
        ParallelAnimation {
            id: openAnim
            NumberAnimation { target: panel; property: "opacity"; from: 0; to: 1; duration: 150; easing.type: Easing.OutCubic }
            NumberAnimation { target: panel; property: "scale"; from: 0.96; to: 1; duration: 190; easing.type: Easing.OutCubic }
            NumberAnimation { target: panel; property: "y"; from: panel.restY + (root.atBottom ? 8 : -8); to: panel.restY; duration: 190; easing.type: Easing.OutCubic }
        }
        ParallelAnimation {
            id: closeAnim
            NumberAnimation { target: panel; property: "opacity"; to: 0; duration: 110; easing.type: Easing.InCubic }
            NumberAnimation { target: panel; property: "scale"; to: 0.97; duration: 110; easing.type: Easing.InCubic }
            onFinished: MenuHost.finishClose()
        }
        ScrollPanel {
            id: flick
            anchors.fill: parent
            anchors.margins: root.padding
            contentHeight: col.implicitHeight
            Column { id: col; width: flick.width; spacing: root.rowSpacing }
        }
    }
}
