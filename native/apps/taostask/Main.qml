// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Window
import Taos 1.0
import Taos.Task 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// taOStask: live graphics card lanes, tasks, priorities, placement, and queue settings.
TaosWindow {
    id: win
    width: 1180
    height: 760
    minimumWidth: 360
    minimumHeight: 480
    title: qsTr("taOStask")
    objectName: "taostaskWindow"

    readonly property bool signedIn: (Taos.session && Taos.session.state === Session.SignedIn) || taskEngine.sampleMode
    readonly property bool narrow: width < 700
    readonly property bool mid: width >= 700 && width < 900
    readonly property bool ultrawide: width >= 2200

    property bool compactMode: false
    property int savedWidth: 1180
    property int savedHeight: 760
    property string currentSection: "now"
    property string selectedJobId: ""

    property alias engine: taskEngine

    connectionText: (!taskEngine.sampleMode && Taos.client && Taos.client.connectionState === Client.Reconnecting)
                    ? qsTr("Can't reach the controller. Retrying.") : ""

    function toggleCompact() {
        if (!compactMode) {
            savedWidth = width
            savedHeight = height
            compactMode = true
            width = 460
            height = Math.max(196, 92 + 104 * Math.max(1, taskEngine.deviceCount))
        } else {
            compactMode = false
            width = Math.max(700, savedWidth)
            height = Math.max(520, savedHeight)
        }
    }

    TaskEngine {
        id: taskEngine
        objectName: "engine"
        running: win.signedIn
        windowVisible: win.visible && win.visibility !== Window.Minimized
    }

    // Keyboard shortcuts (Section 7.4)
    Shortcut { sequences: ["Ctrl+1"]; onActivated: win.currentSection = "now" }
    Shortcut { sequences: ["Ctrl+2"]; onActivated: win.currentSection = "tasks" }
    Shortcut { sequences: ["Ctrl+3"]; onActivated: win.currentSection = "priorities" }
    Shortcut { sequences: ["Ctrl+4"]; onActivated: win.currentSection = "placement" }
    Shortcut { sequences: ["Ctrl+5"]; onActivated: win.currentSection = "settings" }
    Shortcut { sequences: ["Ctrl+Shift+M"]; onActivated: win.toggleCompact() }
    Shortcut { sequences: ["Escape"]; onActivated: win.selectedJobId = "" }

    SignInForm {
        anchors.fill: parent
        visible: !win.signedIn
        appName: qsTr("taOStask")
    }

    Loader {
        id: compactLoader
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        active: win.signedIn && win.compactMode
        visible: active
        sourceComponent: CompactLayout {
            engine: taskEngine
            onExpandRequested: win.toggleCompact()
        }
    }

    Loader {
        id: desktopLoader
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        active: win.signedIn && !win.compactMode && !win.narrow
        visible: active
        sourceComponent: DesktopLayout {
            engine: taskEngine
            currentSection: win.currentSection
            selectedJobId: win.selectedJobId
            mid: win.mid
            ultrawide: win.ultrawide
            onSectionSelected: function(id) { win.currentSection = id }
            onSelectedJobIdChanged: win.selectedJobId = selectedJobId
            onCompactRequested: win.toggleCompact()
        }
    }

    Loader {
        id: phoneLoader
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        active: win.signedIn && !win.compactMode && win.narrow
        visible: active
        sourceComponent: PhoneLayout {
            engine: taskEngine
            currentSection: win.currentSection
            selectedJobId: win.selectedJobId
            onSectionSelected: function(id) { win.currentSection = id }
            onSelectedJobIdChanged: win.selectedJobId = selectedJobId
        }
    }

    // Screen reader live announcements (fires once per step change or action)
    Connections {
        target: taskEngine
        function onAnnouncementChanged() { announcer.text = taskEngine.announcement }
    }
    TaosText {
        id: announcer
        width: 1; height: 1
        opacity: 0
        Accessible.ignored: false
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
}
