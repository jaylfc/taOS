// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The sound menu: wraps the shared AudioMenuBody inside MenuFrame.
MenuFrame {
    id: root
    title: qsTr("Sound")
    Component.onCompleted: forceActiveFocus()

    AudioMenuBody { width: parent.width }

    // Spoken, not shown.
    Item { id: live; width: 1; height: 1; Accessible.role: Accessible.StaticText; Accessible.name: "" }
    Connections { target: Audio; function onAnnouncement(t) { MenuHost.announce(live, t) } }
    Connections { target: Bluetooth; function onAnnouncement(t) { MenuHost.announce(live, t) } }
    Connections { target: Plugins; function onAnnouncement(t) { MenuHost.announce(live, t) } }
}
