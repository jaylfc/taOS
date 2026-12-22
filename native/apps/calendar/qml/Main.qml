// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0
import Taos.Calendar 1.0

// Calendar (registry id `calendar`): native taOS Calendar app with Week grid,
// Popover, Drag/Move, AT-SPI, and mobile layout.
TaosWindow {
    id: win
    width: 1280
    height: 800
    minimumWidth: 360
    minimumHeight: 520
    title: qsTr("Calendar")
    objectName: "calendarWindow"

    readonly property bool phone: width < 720
    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool seen: visible && visibility !== Window.Minimized && visibility !== Window.Hidden

    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    CalendarEngine {
        id: engine
        objectName: "engine"
        client: Taos.client
        active: win.seen && win.signedIn
        onViewModeChanged: {
            if (viewMode === 0) toolbar.viewMode = "day"
            else if (viewMode === 1) toolbar.viewMode = "week"
            else toolbar.viewMode = "month"
        }
    }

    // Navigate to a specific date when the window is activated (focus hook)
    onActiveChanged: if (active && engine.active) engine.refresh()

    // Ground: the theme ground, flat
    Rectangle { anchors.fill: parent; color: TaosStyle.ground }

    // Phone layout uses a StackView, desktop uses a split view
    Loader {
        id: layoutLoader
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        sourceComponent: win.phone ? phoneLayout : desktopLayout
        active: win.signedIn
    }

    Component {
        id: desktopLayout
        DesktopLayout {
            anchors.fill: parent
            eng: engine
            win: win
        }
    }

    Component {
        id: phoneLayout
        PhoneLayout {
            anchors.fill: parent
            eng: engine
            win: win
        }
    }

    SignIn {
        anchors.fill: parent
        visible: !win.signedIn
    }
}
