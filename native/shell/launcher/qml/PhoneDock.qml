// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// The phone's dock: four fixed places with the first four pinned apps, icons only. A place without an app is empty
// room, nothing to press and nothing a screen reader meets.
Item {
    id: d
    objectName: "phoneDock"
    readonly property int places: Launcher.menu.dockPlaces
    property bool tileBlocked: false
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Dock")

    Glass { anchors.fill: parent; kind: "translucent" }
    Row {
        id: row
        x: Style.space(6)
        height: parent.height
        Repeater {
            model: Launcher.menu.dockPins
            delegate: PhoneTile {
                required property var model
                readonly property int place: model.index
                width: (d.width - 2 * row.x) / d.places
                height: row.height
                showName: false
                iconSize: Style.space(52)
                appId: model.appId; name: model.name; icon: model.icon; hasIcon: model.hasIcon
                locationLabel: model.locationLabel; locationKind: model.locationKind
                selected: Launcher.menu.zone === "pinned" && Launcher.menu.index === place
                onActivated: if (!d.tileBlocked) Launcher.menu.activate("pinned", place)
                onContextRequested: if (!d.tileBlocked) Launcher.menu.openContextFor("pinned", place)
                onHovered: Launcher.menu.hover("pinned", place)
            }
        }
    }
}
