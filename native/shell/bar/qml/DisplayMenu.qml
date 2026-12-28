// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The display menu: wraps the shared DisplayMenuBody inside MenuFrame.
MenuFrame {
    id: root
    title: Display.trialActive ? qsTr("Keep this display setting?") : qsTr("Display")
    dismissible: !Display.trialActive
    onDismissAttempt: Display.revert()

    Component.onCompleted: { Display.refresh(); root.focusFirst() }
    function focusFirst() {
        if (Display.trialActive) body.focusConfirm()
        else if (Display.outputs.length > 0) root.moveFocus(true)
    }
    Connections {
        target: Display
        function onTrialChanged() {
            if (Display.trialActive && !body.confirmVisible) Qt.callLater(function () { body.focusConfirm() })
            else if (!Display.trialActive) Qt.callLater(root.focusFirst)
        }
    }

    DisplayMenuBody { id: body; width: parent.width }

    // Spoken, not shown.
    Item { id: live; width: 1; height: 1; Accessible.role: Accessible.StaticText; Accessible.name: "" }
    Connections { target: Display; function onAnnouncement(t) { MenuHost.announce(live, t) } }
}
