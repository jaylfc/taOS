// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import Taos 1.0
import Taos.Style 1.0

// The app window of a native taOS app: themed background, and a banner that says so when the controller cannot be
// reached or the data may be stale (`connectionText` is empty when all is well). On the taOS desktop (KWin) the
// window has the same frame as every other program (`serverFrame`, Taos::desktopDrawsFrame); elsewhere it
// draws the taOS title bar itself (close, minimise, full size) and the compositor draws none.
ApplicationWindow {
    id: root
    property string connectionText: ""
    // The desktop draws the window's frame. Known before the window is made: asked for later, Qt draws a plain one.
    property bool serverFrame: typeof WindowFrame !== "undefined" && WindowFrame.byDesktop === true
    property bool titleBar: !serverFrame
    // An app's own menus, between Edit and View: [{id, text, items: [{id, text, shortcut, enabled, reason}]}].
    property var appMenus: []
    signal menuTriggered(string id)
    color: TaosStyle.ground
    visible: true
    // Without its own title bar the window asks for the compositor's frame (Taos::applyPhoneChrome takes that away too).
    flags: titleBar ? (Qt.Window | Qt.FramelessWindowHint) : Qt.Window
    header: titleBar ? bar : serverFrame ? menuRow : null

    TaosTitleBar {
        id: bar
        window: root
        visible: root.titleBar
    }

    // Menus when the compositor draws the frame: the same menu export for the top bar and the same shortcuts.
    // Only when the bar does not show them after a moment, a row with their button opens above the app's page,
    // so that it never covers a button of the app.
    WindowControl { id: serverMenuControl; window: root }
    Item {
        id: menuRow
        readonly property bool needed: !!serverMenu.item && !serverMenu.item.shownInBar && settled.done
        height: needed ? 32 : 0
        implicitHeight: height
        visible: root.serverFrame
        Rectangle { anchors.fill: parent; color: TaosStyle.surface; visible: menuRow.needed }
        Timer { id: settled; property bool done: false; interval: 1500; running: serverMenu.active; onTriggered: done = true }
        Loader {
            id: serverMenu
            objectName: "serverMenu"
            active: root.serverFrame && !root.titleBar
            anchors.verticalCenter: parent.verticalCenter
            x: parent.width - width - 8
            visible: menuRow.needed
            source: "TaosAppMenu.qml"
            onLoaded: {
                item.window = Qt.binding(() => root)
                item.control = serverMenuControl
                item.extra = Qt.binding(() => root.appMenus !== undefined ? root.appMenus : [])
                item.triggered.connect((id) => { if (root.menuTriggered !== undefined) root.menuTriggered(id) })
            }
        }
    }

    // Over the header too, under popups. Only for a window without the compositor's frame (and not on a phone,
    // which turns the title bar off and stays frameless), and only while its size is the person's to choose.
    ResizeHandles {
        parent: root.contentItem.parent.parent     // the window's root item: the header is outside the content control
        anchors.fill: parent
        z: 100000
        window: root
        visible: root.titleBar && root.visibility !== Window.Maximized && root.visibility !== Window.FullScreen
    }

    Rectangle {
        z: 10
        width: parent.width
        height: visible ? 32 : 0
        visible: root.connectionText.length > 0
        color: TaosStyle.warning
        Text {
            anchors.centerIn: parent
            text: root.connectionText
            color: TaosStyle.ground
            font.pixelSize: TaosStyle.bodySize
        }
    }
}
