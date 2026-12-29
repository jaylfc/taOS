// SPDX-License-Identifier: AGPL-3.0-or-later
// What test_resize_kwin.py resizes and clicks in: a TaosWindow with the worst neighbours of its edges an app has,
// a scroll bar flush with the right edge (as Decisions draws it) and a button 6 px from the bottom left.
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Style 1.0

TaosWindow {
    id: win
    readonly property var args: Qt.application.arguments
    title: "Resize probe"
    width: 600
    height: 450
    minimumWidth: 300
    minimumHeight: 220
    maximumWidth: args.indexOf("--fixed-width") >= 0 ? 600 : 16777215
    Component.onCompleted: {
        if (args.indexOf("--fixed-width") >= 0) minimumWidth = 600
        if (args.indexOf("--framed") >= 0) titleBar = false
        if (args.indexOf("--maximized") >= 0) showMaximized()
    }

    function handles() {
        const top = win.contentItem.parent.parent.children
        for (let i = 0; i < top.length; i++)
            if (top[i].objectName === "resizeHandles") return top[i].visible
        return false
    }
    Timer { interval: 700; running: true; onTriggered: console.log("HANDLES " + win.handles()) }

    Flickable {
        anchors.fill: parent
        contentHeight: 3000
        contentWidth: width
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        onContentYChanged: console.log("SCROLL " + Math.round(contentY))
        C.ScrollBar.vertical: C.ScrollBar {
            policy: C.ScrollBar.AlwaysOn
            contentItem: Rectangle { implicitWidth: 6; radius: 3; color: "gray" }
        }
    }
    Rectangle {
        x: 6
        y: parent.height - height - 6
        width: 24
        height: 24
        color: "gray"
        TapHandler { onTapped: console.log("BUTTON") }
    }
}
